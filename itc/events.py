"""Chat message model and a tiny async event bus."""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Awaitable, Callable

log = logging.getLogger(__name__)


@dataclass(slots=True)
class ChatMessage:
    """A single chat message, normalised across Twitch IRC and simulation."""

    channel: str
    user_login: str
    content: str
    display_name: str = ""
    user_id: str = ""
    message_id: str = ""
    color: str = ""
    tags: dict[str, str] = field(default_factory=dict)
    is_mod: bool = False
    is_broadcaster: bool = False
    is_vip: bool = False
    is_subscriber: bool = False
    is_turbo: bool = False
    timestamp: datetime = field(default_factory=datetime.now)
    emotes: list[dict[str, Any]] = field(default_factory=list)
    # Where the message came from: "chat" (Twitch IRC), "speech" (local
    # microphone), "game" (bridge event) or "twitch" (EventSub).  Conditions
    # that only make sense for one source check this field.
    source: str = "chat"
    event_name: str = ""
    event_value: Any = None
    event_data: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.display_name:
            self.display_name = self.user_login

    @property
    def text(self) -> str:
        return self.content

    @property
    def bits(self) -> int:
        """Bits attached to the message (IRC ``bits`` tag or EventSub cheer)."""
        for key in ("bits", "cheer_bits"):
            raw = self.tags.get(key) if self.tags else None
            if raw:
                try:
                    return int(float(str(raw)))
                except (TypeError, ValueError):
                    pass
        if self.source == "twitch" and self.event_name in ("cheer", "channel_cheer"):
            try:
                return int(float(self.event_value))
            except (TypeError, ValueError):
                pass
            for key in ("bits", "cheer_bits", "bits_used"):
                raw = (self.event_data or {}).get(key)
                if raw:
                    try:
                        return int(float(raw))
                    except (TypeError, ValueError):
                        pass
        return 0

    @property
    def user(self) -> str:
        """The login name (lowercase, no @)."""
        return self.user_login

    def mentions(self, name: str | None = None) -> bool:
        target = (name or "self").lower()
        return target in self.content.lower()

    def __str__(self) -> str:  # pragma: no cover - convenience only
        return f"{self.display_name}: {self.content}"

    @classmethod
    def from_irc(cls, channel: str, tags: dict[str, str], prefix: str,
                 content: str) -> "ChatMessage":
        from .utils import irc_nick_prefix, parse_emotes

        login = irc_nick_prefix(prefix)
        badges = tags.get("badges", "")
        badge_names = {b.split("/", 1)[0] for b in badges.split(",") if b}
        try:
            ts = datetime.fromtimestamp(int(tags.get("tmi-sent-ts", "0")) / 1000)
        except (ValueError, OverflowError):
            ts = datetime.now()

        return cls(
            channel=channel,
            user_login=login,
            content=content,
            display_name=tags.get("display-name") or login,
            user_id=tags.get("user-id", ""),
            message_id=tags.get("id", ""),
            color=tags.get("color", ""),
            tags=tags,
            is_mod=tags.get("mod") == "1" or "moderator" in badge_names,
            is_broadcaster="broadcaster" in badge_names,
            is_vip="vip" in badge_names or tags.get("vip") == "1",
            is_subscriber=tags.get("subscriber") == "1" or "subscriber" in badge_names,
            is_turbo=tags.get("turbo") == "1",
            timestamp=ts,
            emotes=parse_emotes(tags.get("emotes", "")),
        )

    def synthetic(self, **overrides: Any) -> "ChatMessage":
        """Return a copy with fields changed (handy in simulators/tests)."""
        data = {
            "channel": self.channel,
            "user_login": self.user_login,
            "content": self.content,
            "display_name": self.display_name,
            "user_id": self.user_id,
            "message_id": self.message_id,
            "color": self.color,
            "tags": dict(self.tags),
            "is_mod": self.is_mod,
            "is_broadcaster": self.is_broadcaster,
            "is_vip": self.is_vip,
            "is_subscriber": self.is_subscriber,
            "is_turbo": self.is_turbo,
            "timestamp": self.timestamp,
            "emotes": self.emotes,
            "source": self.source,
            "event_name": self.event_name,
            "event_value": self.event_value,
            "event_data": dict(self.event_data),
        }
        data.update(overrides)
        return ChatMessage(**data)


Handler = Callable[["ChatMessage | Any"], Awaitable[None] | None]


class EventBus:
    """Minimal async pub/sub used internally and exposed to user code."""

    def __init__(self) -> None:
        self._handlers: dict[str, list[Handler]] = {}
        self._background: set[asyncio.Task[Any]] = set()

    def on(self, event: str, handler: Handler) -> Handler:
        self._handlers.setdefault(event, []).append(handler)
        return handler

    def off(self, event: str, handler: Handler) -> None:
        handlers = self._handlers.get(event, [])
        if handler in handlers:
            handlers.remove(handler)

    def emit(self, event: str, payload: Any = None) -> list[asyncio.Task[Any]]:
        """Schedule all handlers. Never raises; errors are logged."""
        tasks = []
        for handler in list(self._handlers.get(event, [])):
            try:
                result = handler(payload)
            except Exception:
                log.exception("Event handler %r failed for %r", handler, event)
                continue
            if asyncio.iscoroutine(result):
                task = asyncio.create_task(self._guard(result, handler, event))
                self._background.add(task)
                task.add_done_callback(self._background.discard)
                tasks.append(task)
        return tasks

    async def emit_async(self, event: str, payload: Any = None) -> None:
        """Like :meth:`emit`, but waits for handlers to finish."""
        tasks = self.emit(event, payload)
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    @staticmethod
    async def _guard(coro: Awaitable[None], handler: Handler, event: str) -> None:
        try:
            await coro
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Async event handler %r failed for %r", handler, event)


class RateLimiter:
    """Sliding-window limiter used for outgoing chat messages.

    Twitch allows roughly 20 messages / 30 seconds for normal accounts, and
    100 / 30 seconds for moderators. Conservative defaults avoid slow-mode
    style silent drops.
    """

    def __init__(self, limit: int = 20, window: float = 30.0) -> None:
        self.limit = limit
        self.window = window
        self._sent: list[float] = []
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        async with self._lock:
            while True:
                now = time.monotonic()
                self._sent = [t for t in self._sent if now - t < self.window]
                if len(self._sent) < self.limit:
                    self._sent.append(now)
                    return
                wait = self.window - (now - self._sent[0]) + 0.05
                log.debug("Chat rate limit reached, sleeping %.2fs", wait)
                await asyncio.sleep(wait)
