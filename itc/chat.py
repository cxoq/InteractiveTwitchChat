"""A small, dependency-light Twitch IRC chat client over WebSocket.

Twitch chat is plain IRC with a WebSocket transport.  Implementing it directly
(``aiohttp`` only) keeps the dependency tree tiny and makes the data flow easy
to follow, while still supporting tags, replies and automatic reconnects.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Awaitable, Callable

import aiohttp

from .events import ChatMessage, RateLimiter
from .utils import parse_irc_line

log = logging.getLogger(__name__)

IRC_URL = "wss://irc-ws.chat.twitch.tv:443"
CAPABILITIES = "twitch.tv/tags twitch.tv/commands"
MAX_MESSAGE_LENGTH = 500


class ChatAuthError(RuntimeError):
    """Raised when Twitch rejects the OAuth token."""


class TwitchChat:
    """Connect to a channel's chat and stream :class:`ChatMessage` objects.

    >>> chat = TwitchChat(token="oauth:...", nickname="mybot", channel="me")
    >>> chat.on_message = my_handler
    >>> await chat.start()
    """

    def __init__(
        self,
        token: str,
        nickname: str,
        channel: str,
        *,
        on_message: Callable[[ChatMessage], Awaitable[None]] | None = None,
        on_connect: Callable[[], Awaitable[None]] | None = None,
        on_disconnect: Callable[[], Awaitable[None]] | None = None,
        rate_limit: int = 20,
    ) -> None:
        self.token = token
        self.nickname = nickname.lower().strip()
        self.channel = channel.lower().lstrip("#").strip()
        self.on_message = on_message
        self.on_connect = on_connect
        self.on_disconnect = on_disconnect
        self.connected = False
        self.fatal_error: str | None = None

        self._limiter = RateLimiter(limit=rate_limit, window=30.0)
        self._ws: aiohttp.ClientWebSocketResponse | None = None
        self._session: aiohttp.ClientSession | None = None
        self._task: asyncio.Task[None] | None = None
        self._stopping = False
        self._connected_event = asyncio.Event()

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    async def start(self) -> None:
        if self._task and not self._task.done():
            return
        self._stopping = False
        self._task = asyncio.create_task(self._run(), name="twitch-chat")

    async def stop(self) -> None:
        self._stopping = True
        if self._ws is not None and not self._ws.closed:
            await self._ws.close()
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None
        if self._session and not self._session.closed:
            await self._session.close()
        self.connected = False

    async def wait_connected(self, timeout: float = 15.0) -> bool:
        try:
            await asyncio.wait_for(self._connected_event.wait(), timeout=timeout)
            return True
        except asyncio.TimeoutError:
            return False

    async def _run(self) -> None:
        backoff = 1.0
        while not self._stopping:
            try:
                await self._connect_once()
                backoff = 1.0
            except asyncio.CancelledError:
                raise
            except ChatAuthError as exc:
                self.fatal_error = str(exc)
                log.error("Twitch chat authentication failed: %s", exc)
                log.error("Check twitch.oauth_token / twitch.bot_username and that "
                          "the account matches the token.")
                return
            except Exception as exc:
                log.warning("Chat connection error: %s", exc)
            finally:
                self._was_disconnected()

            if self._stopping:
                break
            log.info("Reconnecting to Twitch chat in %.0fs...", backoff)
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 30.0)

    def _was_disconnected(self) -> None:
        if self.connected:
            self.connected = False
            self._connected_event.clear()
            log.info("Disconnected from Twitch chat")
            if self.on_disconnect:
                asyncio.create_task(self._safe(self.on_disconnect))

    async def _connect_once(self) -> None:
        self._session = aiohttp.ClientSession()
        try:
            self._ws = await self._session.ws_connect(
                IRC_URL, heartbeat=30, max_msg_size=0
            )
            await self._send_raw(f"CAP REQ :{CAPABILITIES}")
            await self._send_raw(f"PASS {self.token}")
            await self._send_raw(f"NICK {self.nickname}")
            await self._send_raw(f"JOIN #{self.channel}")

            async for raw in self._ws:
                if raw.type == aiohttp.WSMsgType.TEXT:
                    for line in raw.data.split("\r\n"):
                        if line:
                            await self._handle_line(line)
                elif raw.type in (aiohttp.WSMsgType.ERROR, aiohttp.WSMsgType.CLOSED):
                    break
        finally:
            if self._ws and not self._ws.closed:
                await self._ws.close()
            if self._session and not self._session.closed:
                await self._session.close()
            self._ws = None
            self._session = None

    async def _handle_line(self, line: str) -> None:
        if line.startswith("PING"):
            await self._send_raw("PONG :tmi.twitch.tv")
            return

        parsed = parse_irc_line(line)
        command = parsed["command"]
        tags = parsed["tags"]

        if command == "PRIVMSG":
            params = parsed["params"]
            if len(params) < 2:
                return
            channel = params[0].lstrip("#")
            message = ChatMessage.from_irc(channel, tags, parsed["prefix"], params[1])
            if self.on_message:
                await self._safe(self.on_message, message)
            return

        if command == "001":
            self.connected = True
            self._connected_event.set()
            log.info("Connected to #%s as %s", self.channel, self.nickname)
            if self.on_connect:
                await self._safe(self.on_connect)
            return

        if command == "NOTICE":
            text = parsed["params"][-1] if parsed["params"] else ""
            if "authentication failed" in text.lower() or "improperly formatted" in text.lower():
                raise ChatAuthError(text)
            log.debug("NOTICE: %s", text)
            return

        if command == "RECONNECT":
            log.info("Twitch asked us to reconnect")
            if self._ws:
                await self._ws.close()

    @staticmethod
    async def _safe(fn: Callable[..., Awaitable[None]], *args: object) -> None:
        try:
            await fn(*args)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Chat callback failed")

    # ------------------------------------------------------------------
    # Sending
    # ------------------------------------------------------------------
    async def send(self, text: str, *, reply_to: str | None = None) -> bool:
        """Send a chat message, respecting Twitch's rate limit."""
        if not text:
            return False
        text = " ".join(text.split("\n")).strip()[:MAX_MESSAGE_LENGTH]
        if not self.connected or self._ws is None or self._ws.closed:
            log.warning("Cannot send chat message (not connected): %s", text)
            return False

        await self._limiter.acquire()
        if reply_to:
            line = f"@reply-parent-msg-id={reply_to} PRIVMSG #{self.channel} :{text}"
        else:
            line = f"PRIVMSG #{self.channel} :{text}"
        await self._send_raw(line)
        log.info("> %s", text)
        return True

    async def _send_raw(self, line: str) -> None:
        if self._ws is not None and not self._ws.closed:
            await self._ws.send_str(line)
