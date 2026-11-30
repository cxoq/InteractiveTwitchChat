"""Local HTTP + Server-Sent-Events server for OBS browser-source overlays.

The overlay page (``overlay_assets/index.html``) connects to ``/events`` and
reacts to JSON events.  Anything the bot wants to show is broadcast here, so
the same assets work in OBS, in a plain browser window, or in a second screen.

    OBS Browser Source ->  http://127.0.0.1:8765/
"""

from __future__ import annotations

import asyncio
import json
import logging
import mimetypes
import webbrowser
from pathlib import Path
from typing import TYPE_CHECKING, Any

from aiohttp import web

if TYPE_CHECKING:  # pragma: no cover
    from .config import Config

log = logging.getLogger(__name__)

KEEPALIVE_INTERVAL = 15.0


class OverlayServer:
    """Serve the overlay page, its assets, media files and the event stream."""

    def __init__(self, config: "Config", assets_dir: Path, media_dir: Path) -> None:
        self.config = config
        self.assets_dir = Path(assets_dir)
        self.media_dir = Path(media_dir)
        self.host = config.overlay.host
        self.port = config.overlay.port
        self.token = config.overlay.token
        self.volume = config.overlay.volume

        self._clients: set[asyncio.Queue[dict[str, Any]]] = set()
        self._runner: web.AppRunner | None = None
        self._site: web.TCPSite | None = None
        self.started = False
        self.events_sent = 0

    # ------------------------------------------------------------------
    # Server lifecycle
    # ------------------------------------------------------------------
    async def start(self) -> None:
        if self.started:
            return
        app = web.Application()
        app.router.add_get("/", self._index)
        app.router.add_get("/health", self._health)
        app.router.add_get("/events", self._events)
        app.router.add_get("/api/state", self._state)
        app.router.add_post("/api/event", self._post_event)
        app.router.add_get("/assets/{path:.*}", self._serve_asset)
        app.router.add_get("/media/{path:.*}", self._serve_media)

        # A browser source keeps an SSE connection open forever.  A short
        # shutdown timeout makes stopping the bot (or switching to a new
        # simulation) immediate instead of waiting on those connections.
        self._runner = web.AppRunner(app, access_log=None, shutdown_timeout=1.0)
        await self._runner.setup()
        self._site = web.TCPSite(self._runner, self.host, self.port)
        try:
            await self._site.start()
        except OSError as exc:
            raise RuntimeError(
                f"Could not start overlay server on {self.host}:{self.port} ({exc}). "
                "Is another program using the port? Change overlay.port in config.yaml."
            ) from exc
        self.started = True
        log.info("Overlay server: %s (OBS browser source: %s)",
                 self.config.overlay.base_url, self.config.overlay.browser_source_url)

        if self.config.overlay.open_browser:
            self.open_browser()

    async def stop(self) -> None:
        # Ask every open browser source to leave its SSE loop before cleanup.
        for queue in list(self._clients):
            try:
                queue.put_nowait({"type": "__bye__"})
            except asyncio.QueueFull:
                pass
        if self._runner:
            await self._runner.cleanup()
        self._runner = None
        self._site = None
        self.started = False
        self._clients.clear()

    def open_browser(self, url: str | None = None) -> None:
        target = url or self.config.overlay.browser_source_url
        try:
            webbrowser.open(target)
        except Exception:
            log.debug("Could not open a browser", exc_info=True)

    # ------------------------------------------------------------------
    # Broadcasting
    # ------------------------------------------------------------------
    async def send(self, event_type: str, **payload: Any) -> None:
        """Broadcast an event to every connected overlay."""
        message = {"type": event_type, **payload}
        self.events_sent += 1
        dead = []
        for queue in list(self._clients):
            try:
                queue.put_nowait(message)
            except asyncio.QueueFull:
                dead.append(queue)
        for queue in dead:
            self._clients.discard(queue)
        if not self._clients:
            log.debug("Overlay event with no clients connected: %s", event_type)

    async def show_media(self, url: str, *, kind: str = "video",
                         volume: float | None = None, duration: float = 0.0,
                         position: str = "center", size: str = "contain",
                         title: str = "") -> None:
        await self.send(
            "media", url=url, kind=kind,
            volume=self.volume if volume is None else volume,
            duration=duration, position=position, size=size, title=title,
        )

    async def show_image(self, url: str, *, duration: float = 5.0,
                         position: str = "center", size: str = "contain") -> None:
        await self.send("media", url=url, kind="image", duration=duration,
                        position=position, size=size, volume=0)

    async def show_text(self, text: str, *, duration: float = 4.0,
                        position: str = "bottom", style: str = "caption") -> None:
        await self.send("text", text=text, duration=duration,
                        position=position, style=style)

    async def show_alert(self, text: str, *, duration: float = 3.0,
                         title: str = "") -> None:
        await self.send("alert", text=text, duration=duration, title=title)

    async def play_sound(self, url: str, *, volume: float | None = None) -> None:
        await self.send("sound", url=url,
                        volume=self.volume if volume is None else volume)

    async def canvas(self, op: str, **fields: Any) -> None:
        """Draw one primitive on the overlay canvas (pixel, rect, line, text)."""
        await self.send("canvas", op=str(op), **fields)

    async def canvas_clear(self) -> None:
        await self.send("canvas", op="clear")

    async def clear(self) -> None:
        await self.send("clear")

    # ------------------------------------------------------------------
    # Routes
    # ------------------------------------------------------------------
    async def _index(self, request: web.Request) -> web.StreamResponse:
        index = self.assets_dir / "index.html"
        if not index.is_file():
            return web.Response(
                text="overlay_assets/index.html is missing. Re-download the repo "
                     "or point overlay.assets_dir at the folder that contains it.",
                status=500,
            )
        return web.FileResponse(index, headers={"Cache-Control": "no-store"})

    async def _health(self, request: web.Request) -> web.Response:
        return web.json_response({"ok": True, "clients": len(self._clients)})

    async def _state(self, request: web.Request) -> web.Response:
        return web.json_response({
            "ok": True,
            "channel": self.config.channel,
            "clients": len(self._clients),
            "events_sent": self.events_sent,
            "volume": self.volume,
        })

    async def _post_event(self, request: web.Request) -> web.Response:
        if not self._authorized(request):
            return web.json_response({"error": "unauthorized"}, status=401)
        try:
            payload = await request.json()
        except (json.JSONDecodeError, ValueError):
            return web.json_response({"error": "invalid JSON"}, status=400)
        if not isinstance(payload, dict) or "type" not in payload:
            return web.json_response({"error": "expected {'type': ...}"}, status=400)
        event_type = str(payload.pop("type"))
        await self.send(event_type, **payload)
        return web.json_response({"ok": True, "clients": len(self._clients)})

    async def _events(self, request: web.Request) -> web.StreamResponse:
        if not self._authorized(request):
            return web.Response(text="unauthorized", status=401)

        response = web.StreamResponse(
            status=200,
            reason="OK",
            headers={
                "Content-Type": "text/event-stream; charset=utf-8",
                "Cache-Control": "no-cache, no-transform",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )
        await response.prepare(request)

        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=200)
        self._clients.add(queue)
        log.info("Overlay connected (%d total)", len(self._clients))
        try:
            await response.write(
                b"event: hello\ndata: " +
                json.dumps({"type": "hello", "volume": self.volume}).encode() + b"\n\n"
            )
            while True:
                try:
                    message = await asyncio.wait_for(queue.get(), KEEPALIVE_INTERVAL)
                    if message.get("type") == "__bye__":
                        break
                    data = json.dumps(message, ensure_ascii=False)
                    await response.write(
                        f"data: {data}\n\n".encode("utf-8")
                    )
                except asyncio.TimeoutError:
                    await response.write(b": keepalive\n\n")
        except (asyncio.CancelledError, ConnectionResetError):
            pass
        finally:
            self._clients.discard(queue)
            log.info("Overlay disconnected (%d left)", len(self._clients))
        return response

    async def _serve_asset(self, request: web.Request) -> web.StreamResponse:
        return self._file_response(self.assets_dir, request.match_info["path"])

    async def _serve_media(self, request: web.Request) -> web.StreamResponse:
        return self._file_response(self.media_dir, request.match_info["path"],
                                   cache=False)

    def _file_response(self, root: Path, relative: str,
                       cache: bool = True) -> web.StreamResponse:
        safe = self._safe_path(root, relative)
        if safe is None:
            return web.Response(text="not found", status=404)
        headers: dict[str, str] = {} if cache else {"Cache-Control": "no-store"}
        content_type = mimetypes.guess_type(safe.name)[0]
        if content_type:
            headers["Content-Type"] = content_type
        return web.FileResponse(safe, headers=headers)

    @staticmethod
    def _safe_path(root: Path, relative: str) -> Path | None:
        try:
            root = root.resolve()
            candidate = (root / relative).resolve()
            candidate.relative_to(root)
        except (ValueError, OSError):
            return None
        return candidate if candidate.is_file() else None

    def _authorized(self, request: web.Request) -> bool:
        if not self.token:
            return True
        supplied = request.query.get("token") or request.headers.get("X-Overlay-Token")
        return supplied == self.token
