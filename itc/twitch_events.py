"""Twitch EventSub over WebSocket plus a periodic viewer-count poll.

Chat over IRC only carries messages.  Follows, subscriptions, cheers, raids
and stream online/offline are delivered by EventSub.  Everything here is
optional: when ``eventsub.enabled`` is false the bot behaves exactly as before
and the related Studio conditions simply never match.

Notifications are injected with :meth:`InteractiveBot.feed_event` using
``source == "twitch"`` and a short, stable event name:

===============  =======================  ========================
EventSub type    ``event_name``           ``value``
===============  =======================  ========================
channel.follow   ``follow``               ``0``
channel.subscribe ``subscribe``           subscription tier (int)
channel.cheer    ``cheer``                bits
channel.raid     ``raid``                 viewers
stream.online    ``online``               ``None``
stream.offline   ``offline``              ``None``
===============  =======================  ========================
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import TYPE_CHECKING, Any

import aiohttp

if TYPE_CHECKING:  # pragma: no cover
    from .bot import InteractiveBot
    from .config import EventSubConfig
    from .twitch_api import TwitchAPI

log = logging.getLogger(__name__)

EVENTSUB_URL = "wss://eventsub.wss.twitch.tv/ws"

# type -> (version, required condition keys)
SUBSCRIPTIONS: dict[str, tuple[str, tuple[str, ...]]] = {
    "channel.follow": ("2", ("broadcaster_user_id", "moderator_user_id")),
    "channel.subscribe": ("1", ("broadcaster_user_id",)),
    "channel.cheer": ("1", ("broadcaster_user_id",)),
    "channel.raid": ("1", ("to_broadcaster_user_id",)),
    "stream.online": ("1", ("broadcaster_user_id",)),
    "stream.offline": ("1", ("broadcaster_user_id",)),
}

_EVENT_NAMES = {
    "channel.follow": "follow",
    "channel.subscribe": "subscribe",
    "channel.cheer": "cheer",
    "channel.raid": "raid",
    "stream.online": "online",
    "stream.offline": "offline",
}


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def parse_notification(message: dict[str, Any]) -> dict[str, Any] | None:
    """Turn an EventSub notification payload into a bot event dict.

    Pure function so the mapping can be unit tested without a WebSocket.
    Returns ``None`` for unsupported notification types.
    """
    metadata = message.get("metadata") or {}
    subscription = message.get("subscription") or {}
    event = message.get("payload", {}).get("event") or {}
    kind = str(subscription.get("type") or metadata.get("subscription_type") or "")
    name = _EVENT_NAMES.get(kind)
    if not name:
        return None

    user = ""
    value: Any = None
    data: dict[str, Any] = {"type": kind}

    if kind == "channel.follow":
        user = event.get("user_name") or event.get("user_login") or ""
        value = 0
    elif kind == "channel.subscribe":
        user = event.get("user_name") or event.get("user_login") or ""
        value = _as_int(event.get("tier"), 1) or 1
        data.update({k: event.get(k) for k in ("tier", "is_gift") if k in event})
    elif kind == "channel.cheer":
        user = event.get("user_name") or event.get("user_login") or ""
        value = _as_int(event.get("bits"))
    elif kind == "channel.raid":
        user = event.get("from_broadcaster_user_name") or event.get(
            "from_broadcaster_user_login") or ""
        value = _as_int(event.get("viewers"))
    elif kind in ("stream.online", "stream.offline"):
        data["started_at"] = event.get("started_at", "")

    if not data.get("user_login"):
        data["user_login"] = str(event.get("user_login") or "").lower()
    return {"name": name, "user": user, "value": value, "data": data}


class EventSubClient:
    """One EventSub WebSocket session with reconnect + viewer polling."""

    def __init__(self, bot: "InteractiveBot", api: "TwitchAPI",
                 config: "EventSubConfig") -> None:
        self.bot = bot
        self.api = api
        self.config = config
        self.enabled = bool(getattr(config, "enabled", False))
        self.poll_seconds = max(
            10.0, float(getattr(config, "viewer_poll_seconds", 60.0) or 60.0))
        self.started = False
        self.session_id = ""
        self.subscribed: list[str] = []
        self._session: aiohttp.ClientSession | None = None
        self._stop = asyncio.Event()
        self._tasks: list[asyncio.Task[Any]] = []

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    async def start(self) -> bool:
        if not self.enabled or self.started:
            return False
        if self.api.dry_run or not self.api.user_id:
            log.warning("EventSub needs a valid user token with Helix access; "
                        "it will stay off for this session.")
            return False
        self._stop.clear()
        self._session = aiohttp.ClientSession()
        self.started = True
        self._tasks = [
            asyncio.create_task(self._run(), name="itc-eventsub"),
            asyncio.create_task(self._poll_viewers(), name="itc-viewers"),
        ]
        log.info("EventSub: connecting to Twitch...")
        return True

    async def stop(self) -> None:
        self._stop.set()
        for task in self._tasks:
            task.cancel()
        for task in self._tasks:
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass
        self._tasks = []
        if self._session and not self._session.closed:
            await self._session.close()
        self._session = None
        self.started = False
        self.subscribed = []

    # ------------------------------------------------------------------
    # WebSocket loop
    # ------------------------------------------------------------------
    async def _run(self) -> None:
        backoff = 1.0
        while not self._stop.is_set():
            url = EVENTSUB_URL
            try:
                url = await self._connect_once(url)
                backoff = 1.0
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning("EventSub connection failed: %s", exc)
            if self._stop.is_set():
                break
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 60.0)

    async def _connect_once(self, url: str) -> str:
        assert self._session is not None
        async with self._session.ws_connect(url, heartbeat=30) as ws:
            reconnect_url = ""
            async for message in ws:
                if message.type == aiohttp.WSMsgType.TEXT:
                    try:
                        payload = json.loads(message.data)
                    except ValueError:
                        continue
                    metadata = payload.get("metadata") or {}
                    kind = metadata.get("message_type")
                    if kind == "session_welcome":
                        session = payload.get("payload", {}).get("session", {})
                        self.session_id = str(session.get("id", ""))
                        log.info("EventSub session %s connected", self.session_id)
                        await self._subscribe_all()
                    elif kind == "session_keepalive":
                        continue
                    elif kind == "notification":
                        await self._handle_notification(payload)
                    elif kind == "session_reconnect":
                        reconnect_url = str(
                            payload.get("payload", {}).get("session", {})
                            .get("reconnect_url", ""))
                    elif kind == "revocation":
                        sub = payload.get("payload", {}).get("subscription", {})
                        log.warning("EventSub subscription revoked: %s (%s)",
                                    sub.get("type"), sub.get("status"))
                elif message.type in (aiohttp.WSMsgType.CLOSED,
                                      aiohttp.WSMsgType.ERROR):
                    break
            return reconnect_url

    async def _subscribe_all(self) -> None:
        broadcaster = self.api.broadcaster_id
        moderator = self.api.user_id
        if not broadcaster:
            log.warning("EventSub: no broadcaster id, skipping subscriptions")
            return
        for kind, (version, _keys) in SUBSCRIPTIONS.items():
            condition: dict[str, Any] = {}
            if kind == "channel.raid":
                condition["to_broadcaster_user_id"] = broadcaster
            else:
                condition["broadcaster_user_id"] = broadcaster
            if kind == "channel.follow":
                condition["moderator_user_id"] = moderator
            try:
                await self.api.create_eventsub_subscription(
                    self.session_id, kind, version, condition)
                self.subscribed.append(kind)
            except Exception as exc:
                log.warning("EventSub could not subscribe to %s: %s", kind, exc)
        log.info("EventSub: %d subscription(s) active", len(self.subscribed))

    async def _handle_notification(self, payload: dict[str, Any]) -> None:
        parsed = parse_notification(payload)
        if parsed is None:
            return
        name = parsed["name"]
        if name == "online":
            self.bot.vars["live"] = True
        elif name == "offline":
            self.bot.vars["live"] = False
            self.bot.vars["viewer_count"] = 0
        try:
            await self.bot.feed_event(
                "twitch", name, user=parsed["user"],
                value=parsed["value"], data=parsed["data"],
            )
        except Exception:
            log.exception("Could not route EventSub %s into rules", name)

    # ------------------------------------------------------------------
    # Viewer count
    # ------------------------------------------------------------------
    async def _poll_viewers(self) -> None:
        while not self._stop.is_set():
            try:
                await self.refresh_viewers()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.debug("Viewer count refresh failed: %s", exc)
            try:
                await asyncio.wait_for(self._stop.wait(), self.poll_seconds)
            except asyncio.TimeoutError:
                continue

    async def refresh_viewers(self) -> int:
        """Update ``bot.vars['viewer_count']`` from Helix (60s by default)."""
        stream = await self.api.get_streams(self.bot.channel)
        count = int(stream.get("viewer_count", 0)) if stream else 0
        self.bot.vars["viewer_count"] = count
        self.bot.vars["live"] = bool(stream)
        return count


__all__ = ["EventSubClient", "SUBSCRIPTIONS", "parse_notification"]
