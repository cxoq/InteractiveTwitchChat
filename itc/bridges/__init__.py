"""Local WebSocket bridge between the bot and stream games.

Games (a browser canvas, a desktop tool, an OBS script) connect to a WebSocket
on ``127.0.0.1`` and exchange small JSON messages.  Everything stays on the
machine: the bridge only listens on the loopback interface and every connection
must present the shared token.

Message schema
--------------

Game -> bot::

    {"type": "event", "name": "snake_died", "user": "erenb",
     "value": 12, "data": {"score": 12}}
    {"type": "command", "name": "spawn_apple", "args": {"x": 4, "y": 7}}
    {"type": "reply", "id": "abc", "ok": true, "data": {...}}

Bot -> game::

    {"type": "command", "name": "move", "args": {"dx": 1}, "id": "..."}
    {"type": "hello", "name": "interactive-twitch-chat"}

Events are fed into the normal rule pipeline as messages with
``source == "game"``; ``bot.bridge.on(name, callback)`` also exposes them to
plain Python code.  ``await bot.bridge.send(name, **args)`` sends a command to
every connected game, and :meth:`BridgeServer.request` waits for the matching
``reply`` and raises :class:`BridgeError` on timeout.
"""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
from collections import defaultdict
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Awaitable, Callable

from aiohttp import WSMsgType, web

if TYPE_CHECKING:  # pragma: no cover
    from ..config import BridgeConfig

log = logging.getLogger(__name__)

Handler = Callable[["BridgeEvent"], Awaitable[None] | None]
CommandHandler = Callable[[dict[str, Any]], Awaitable[None] | None]


class BridgeError(RuntimeError):
    """Raised when the bridge cannot deliver a command in time."""


@dataclass
class BridgeEvent:
    """One event sent by a connected game."""

    name: str
    user: str = ""
    value: Any = None
    data: dict[str, Any] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict)


class BridgeServer:
    """Authenticated loopback WebSocket endpoint for game events."""

    def __init__(self, bot: Any, config: "BridgeConfig") -> None:
        self.bot = bot
        self.config = config
        self.host = getattr(config, "host", "127.0.0.1") or "127.0.0.1"
        self.port = int(getattr(config, "port", 8790) or 8790)
        self.command_timeout = float(
            getattr(config, "command_timeout", 5.0) or 5.0)
        configured = str(getattr(config, "token", "") or "").strip()
        # An empty token is replaced by a fresh random per-session secret, so a
        # bridge that only listens on loopback is never reachable by accident.
        self.token = configured or secrets.token_urlsafe(18)
        self.token_generated = not configured
        self.enabled = bool(getattr(config, "enabled", True))

        self._clients: set[web.WebSocketResponse] = set()
        self._event_handlers: dict[str, list[Handler]] = defaultdict(list)
        self._command_handlers: dict[str, list[CommandHandler]] = defaultdict(list)
        self._pending: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self._runner: web.AppRunner | None = None
        self._site: web.TCPSite | None = None
        self.started = False
        self.events_received = 0
        self.commands_sent = 0

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    async def start(self) -> bool:
        if self.started or not self.enabled:
            return False
        app = web.Application()
        app.router.add_get("/ws", self._websocket)
        app.router.add_get("/health", self._health)
        self._runner = web.AppRunner(app, access_log=None, shutdown_timeout=1.0)
        await self._runner.setup()
        self._site = web.TCPSite(self._runner, self.host, self.port)
        try:
            await self._site.start()
        except OSError as exc:
            await self._runner.cleanup()
            self._runner = None
            self._site = None
            log.warning(
                "Game bridge could not start on %s:%s (%s); the bot keeps "
                "running without it.", self.host, self.port, exc)
            return False
        self.started = True
        log.info("Game bridge: ws://%s:%s/ws (token %s)",
                 self.host, self.port,
                 "generated for this session" if self.token_generated
                 else "from config")
        return True

    async def stop(self) -> None:
        for future in self._pending.values():
            if not future.done():
                future.set_exception(BridgeError("The bridge is shutting down."))
        self._pending.clear()
        for ws in list(self._clients):
            try:
                await ws.close()
            except Exception:  # pragma: no cover - best effort
                pass
        self._clients.clear()
        if self._runner:
            await self._runner.cleanup()
        self._runner = None
        self._site = None
        self.started = False

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def on(self, name: str, callback: Handler) -> Handler:
        """Register a callback for one game event name."""
        self._event_handlers[str(name)].append(callback)
        return callback

    def off(self, name: str, callback: Handler) -> None:
        handlers = self._event_handlers.get(str(name), [])
        if callback in handlers:
            handlers.remove(callback)

    def on_command(self, name: str, callback: CommandHandler) -> CommandHandler:
        """Register a handler for a command sent by the game."""
        self._command_handlers[str(name)].append(callback)
        return callback

    @property
    def connected(self) -> int:
        return len(self._clients)

    async def send(self, name: str, **args: Any) -> int:
        """Send a command to every connected game; returns clients reached."""
        return await self._broadcast_command(name, args, request_id=None)

    async def request(self, name: str, args: dict[str, Any] | None = None,
                      *, timeout: float | None = None) -> dict[str, Any]:
        """Send a command and wait for the game's ``reply``.

        Raises :class:`BridgeError` when no game is connected or the reply does
        not arrive in time.
        """
        if not self._clients:
            raise BridgeError("No game is connected to the bridge.")
        request_id = secrets.token_hex(8)
        future: asyncio.Future[dict[str, Any]] = (
            asyncio.get_running_loop().create_future())
        self._pending[request_id] = future
        try:
            await self._broadcast_command(name, args or {}, request_id=request_id)
            return await asyncio.wait_for(
                future, timeout=self.command_timeout if timeout is None else timeout)
        except asyncio.TimeoutError as exc:
            raise BridgeError(
                f"The game did not answer '{name}' in time.") from exc
        finally:
            self._pending.pop(request_id, None)

    # ------------------------------------------------------------------
    # Transport
    # ------------------------------------------------------------------
    async def _broadcast_command(self, name: str, args: dict[str, Any], *,
                                 request_id: str | None) -> int:
        message: dict[str, Any] = {"type": "command", "name": str(name),
                                   "args": dict(args or {})}
        if request_id:
            message["id"] = request_id
        sent = 0
        for ws in list(self._clients):
            try:
                await ws.send_json(message)
                sent += 1
            except Exception:
                self._clients.discard(ws)
        self.commands_sent += sent
        return sent

    def _authorized(self, request: web.Request) -> bool:
        supplied = (request.query.get("token")
                    or request.headers.get("X-Bridge-Token", ""))
        return secrets.compare_digest(str(supplied), self.token)

    async def _health(self, request: web.Request) -> web.Response:
        return web.json_response({
            "ok": True, "started": self.started, "clients": len(self._clients),
        })

    async def _websocket(self, request: web.Request) -> web.StreamResponse:
        if not self._authorized(request):
            return web.Response(text="unauthorized", status=401)
        ws = web.WebSocketResponse(heartbeat=30.0)
        await ws.prepare(request)
        self._clients.add(ws)
        log.info("Game bridge client connected (%d total)", len(self._clients))
        try:
            await ws.send_json({"type": "hello", "name": "interactive-twitch-chat"})
            async for message in ws:
                if message.type == WSMsgType.TEXT:
                    await self.handle_text(message.data)
                elif message.type == WSMsgType.ERROR:
                    log.debug("Bridge socket error: %s", ws.exception())
        finally:
            self._clients.discard(ws)
            log.info("Game bridge client disconnected (%d left)",
                     len(self._clients))
        return ws

    async def handle_text(self, raw: str) -> None:
        """Handle one inbound JSON message (also used by tests)."""
        try:
            payload = json.loads(raw)
        except (TypeError, ValueError):
            log.warning("Bridge ignored invalid JSON")
            return
        if not isinstance(payload, dict):
            log.warning("Bridge ignored a non-object message")
            return
        kind = str(payload.get("type", "")).lower()
        if kind == "event":
            await self._dispatch_event(BridgeEvent(
                name=str(payload.get("name", "")),
                user=str(payload.get("user", "") or ""),
                value=payload.get("value"),
                data=payload.get("data") if isinstance(payload.get("data"), dict)
                else {},
                raw=payload,
            ))
        elif kind == "command":
            await self._dispatch_command(str(payload.get("name", "")),
                                         payload.get("args"))
        elif kind == "reply":
            self._resolve_reply(str(payload.get("id", "")), payload)
        else:
            log.debug("Bridge ignored unknown message type %r", kind)

    async def _dispatch_event(self, event: BridgeEvent) -> None:
        if not event.name:
            return
        self.events_received += 1
        for callback in list(self._event_handlers.get(event.name, [])):
            try:
                result = callback(event)
                if asyncio.iscoroutine(result):
                    await result
            except Exception:
                log.exception("Bridge handler for %r failed", event.name)
        feed = getattr(self.bot, "feed_event", None)
        if feed is not None:
            try:
                await feed(
                    "game", event.name, user=event.user,
                    value=event.value, data=event.data,
                )
            except Exception:
                log.exception("Could not route game event %r into rules",
                              event.name)

    async def _dispatch_command(self, name: str, args: Any) -> None:
        if not name:
            return
        payload = args if isinstance(args, dict) else {"value": args}
        handlers = list(self._command_handlers.get(name, []))
        if not handlers:
            log.debug("Bridge received command %r with no handler", name)
        for callback in handlers:
            try:
                result = callback(payload)
                if asyncio.iscoroutine(result):
                    await result
            except Exception:
                log.exception("Bridge command handler for %r failed", name)

    def _resolve_reply(self, request_id: str, payload: dict[str, Any]) -> None:
        future = self._pending.get(request_id)
        if future is None or future.done():
            return
        future.set_result(payload)


__all__ = ["BridgeError", "BridgeEvent", "BridgeServer"]
