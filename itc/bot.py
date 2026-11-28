"""The main bot object that ties chat, rules, OBS, overlay and media together."""

from __future__ import annotations

import asyncio
import importlib.util
import logging
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, Awaitable, Callable
from urllib.parse import quote

from . import commands as command_module
from .chat import TwitchChat
from .config import Config
from .dicts import DictStore
from .events import ChatMessage, EventBus
from .games import Poll, Raffle
from .media import MediaItem, MediaQueue
from .obs import OBSController
from .overlay import OverlayServer
from .rules import RuleBook
from .tts import Speaker
from .twitch_api import TwitchAPI

if TYPE_CHECKING:  # pragma: no cover
    from .simulate import ChatSimulator

log = logging.getLogger(__name__)


class InteractiveBot:
    """Your stream's new co-pilot.

    Minimal usage::

        from itc import Config, InteractiveBot

        async def main():
            bot = InteractiveBot(Config.load("config.yaml"))
            bot.rules.nth(1000, actions.ban_author())
            await bot.run()
    """

    def __init__(self, config: Config) -> None:
        self.config = config
        self.channel = config.channel
        self.events = EventBus()
        self.rules = RuleBook(self)
        self.commands = command_module.CommandRegistry(self)

        self.api = TwitchAPI(
            client_id=config.twitch.client_id,
            client_secret=config.twitch.client_secret,
            user_token=config.twitch.oauth_token,
            dry_run=config.dry_run,
        )
        self.obs = OBSController(config.obs)
        self.overlay = OverlayServer(config, config.assets_dir, config.media_dir)
        self.media = MediaQueue(self)
        self.speaker = Speaker(
            voice=config.tts.voice, rate=config.tts.rate,
            max_chars=config.tts.max_chars,
        )

        self.chat: TwitchChat | None = None
        self.message_count = 0
        self.started_at = time.time()
        self.simulating = False
        self.active_raffle: Raffle | None = None
        self.active_poll: Poll | None = None

        # Shared runtime state for visual programs (Studio): global variables
        # that blocks can read/write, exposed as ``{name}`` placeholders.
        self.vars: dict[str, Any] = {}

        # Named dictionaries (``budget/erenb = 87``).  The Studio swaps in a
        # file-backed store; the in-memory one keeps plain library use simple.
        self.dicts = DictStore()

        # Studio's dashboard can pause rule evaluation without stopping chat,
        # commands or the overlay.
        self.rules_enabled = True

        self._stop_event = asyncio.Event()
        self._closed = False
        self._simulator: "ChatSimulator | None" = None

        # Built-ins first, so rules files loaded later can override them.
        command_module.register_builtin_commands(self)

    # ------------------------------------------------------------------
    # Public helpers / decorators
    # ------------------------------------------------------------------
    @property
    def uptime(self) -> float:
        return time.time() - self.started_at

    def is_admin(self, message: ChatMessage) -> bool:
        """Broadcaster, configured admins, and (optionally) moderators."""
        if message.is_broadcaster:
            return True
        admins = {u.lower().lstrip("@") for u in self.config.commands.admin_users}
        if message.user_login in admins:
            return True
        return bool(self.config.commands.allow_mods and message.is_mod)

    def command(self, name: str, *, admin: bool = False, help: str = "",
                usage: str = "", aliases: tuple[str, ...] | list[str] = ()) -> Callable:
        """Decorator to register a chat command::

            @bot.command("hype", help="Hype chat up")
            async def hype(ctx):
                await ctx.reply("HYPE!")
        """
        def decorator(fn: Callable) -> Callable:
            self.commands.register(name, fn, admin=admin, help=help,
                                   usage=usage, aliases=aliases)
            return fn

        return decorator

    def on_message(self, fn: Callable[[ChatMessage], Any]) -> Callable:
        """Decorator for a raw message callback (in addition to rules)."""
        self.events.on("message", fn)
        return fn

    # ------------------------------------------------------------------
    # Chat / actions
    # ------------------------------------------------------------------
    async def send(self, text: str, *, reply_to: str | None = None) -> bool:
        if not text:
            return False
        if self.simulating:
            log.info("[BOT] %s", text)
            self.events.emit("bot_message", text)
            return True
        if not self.chat:
            log.debug("No chat connection; dropping message: %s", text)
            return False
        return await self.chat.send(text, reply_to=reply_to)

    async def ban(self, user: str, *, reason: str = "", duration: int | None = None,
                  user_id: str = "") -> bool:
        if not self.api.broadcaster_id and not self.api.dry_run:
            await self.api.get_broadcaster_id(self.channel)
        return await self.api.ban(user, reason=reason, duration=duration,
                                  user_id=user_id)

    async def unban(self, user: str) -> bool:
        if not self.api.broadcaster_id and not self.api.dry_run:
            await self.api.get_broadcaster_id(self.channel)
        return await self.api.unban(user)

    async def delete_message(self, message_id: str) -> bool:
        return await self.api.delete_message(message_id)

    async def announce(self, text: str, color: str = "primary") -> bool:
        return await self.api.announce(text, color=color)

    async def shoutout(self, user: str) -> bool:
        if not self.api.broadcaster_id and not self.api.dry_run:
            await self.api.get_broadcaster_id(self.channel)
        return await self.api.shoutout(user)

    async def speak(self, text: str, *, voice: str = "") -> bool:
        if not self.config.tts.enabled:
            return False
        if voice:
            from .tts import Speaker

            return await Speaker(voice=voice, rate=self.config.tts.rate).speak(text)
        return await self.speaker.speak(text)

    # ------------------------------------------------------------------
    # Games
    # ------------------------------------------------------------------
    async def start_raffle(self, *, duration: float = 120.0, keyword: str = "!join",
                           winners: int = 1) -> Raffle:
        if self.active_raffle and self.active_raffle.active:
            await self.active_raffle.stop_timer()
            self.active_raffle.active = False
        raffle = Raffle(self, keyword=keyword, duration=duration, winners=winners)
        self.active_raffle = raffle
        await raffle.start()
        return raffle

    async def draw_raffle(self) -> list[ChatMessage]:
        if not self.active_raffle or not self.active_raffle.active:
            return []
        return await self.active_raffle.draw()

    async def start_poll(self, question: str, options: list[str], *,
                         duration: float = 120.0) -> Poll:
        if self.active_poll and self.active_poll.active:
            self.active_poll.active = False
            await self.active_poll.stop_timer()
        poll = Poll(self, question=question, options=options, duration=duration)
        self.active_poll = poll
        await poll.start()
        return poll

    async def end_poll(self) -> list[tuple[str, int]]:
        if not self.active_poll:
            return []
        return await self.active_poll.finish()

    # ------------------------------------------------------------------
    # Media helpers
    # ------------------------------------------------------------------
    def resolve_media_path(self, path: str) -> Path | None:
        """Resolve a local media file (URLs return None)."""
        raw = (path or "").strip()
        if not raw or raw.startswith(("http://", "https://", "//", "data:")):
            return None
        candidate = Path(raw).expanduser()
        if not candidate.is_absolute():
            candidate = self.config.media_dir / candidate
        try:
            candidate = candidate.resolve()
        except OSError:
            return None
        if not candidate.is_file():
            log.warning("Media file not found: %s (media_dir=%s)",
                        raw, self.config.media_dir)
            return None
        return candidate

    def media_url(self, path: str) -> str:
        """Turn a media path into a URL the overlay server can serve."""
        raw = (path or "").strip()
        if raw.startswith(("http://", "https://", "//", "data:")):
            return raw
        candidate = Path(raw).expanduser()
        if not candidate.is_absolute():
            candidate = self.config.media_dir / candidate
        try:
            relative = candidate.resolve().relative_to(self.config.media_dir)
        except (ValueError, OSError):
            log.warning("Media %r is outside media_dir and cannot be served to the "
                        "overlay; use an absolute path with OBS or move the file "
                        "into %s.", raw, self.config.media_dir)
            return ""
        return "/media/" + quote(relative.as_posix())

    # ------------------------------------------------------------------
    # Message pipeline
    # ------------------------------------------------------------------
    async def handle_message(self, message: ChatMessage) -> None:
        """Process one message: stats, raffle, rules, then commands."""
        self.message_count += 1
        self.events.emit("message", message)

        if self.simulating:
            log.info("[CHAT] %s: %s", message.display_name, message.content)

        try:
            raffle = self.active_raffle
            if raffle and raffle.active and raffle.matches(message):
                raffle.enter(message)
        except Exception:
            log.exception("Raffle hook failed")

        try:
            if self.rules_enabled:
                await self.rules.dispatch(message)
        except Exception:
            log.exception("Rule dispatch failed")

        try:
            await self.commands.handle(message)
        except Exception:
            log.exception("Command handling failed")

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    async def run(self, simulator: "ChatSimulator | None" = None) -> None:
        if simulator is not None:
            self.simulating = True
            self._simulator = simulator
        try:
            await self._startup()
            if simulator is not None:
                asyncio.create_task(simulator.run(), name="chat-simulator")
            await self._stop_event.wait()
        finally:
            await self._shutdown()

    async def _startup(self) -> None:
        self.config.ensure_dirs()
        self.started_at = time.time()

        await self.api.start()
        if not self.api.dry_run:
            await self.api.get_broadcaster_id(self.channel)

        await self.obs.connect()

        if self.config.overlay.enabled:
            await self.overlay.start()
        await self.media.start()

        if not self.simulating and self._simulator is None:
            self.chat = TwitchChat(
                token=self.config.twitch.token,
                nickname=self.config.twitch.bot_username,
                channel=self.channel,
                on_message=self.handle_message,
                on_connect=self._on_chat_connect,
                on_disconnect=self._on_chat_disconnect,
            )
            await self.chat.start()
            connected = await self.chat.wait_connected(timeout=20)
            if not connected:
                if self.chat.fatal_error:
                    raise RuntimeError(
                        f"Twitch chat authentication failed: {self.chat.fatal_error}"
                    )
                log.warning("Chat has not connected yet; it will keep retrying.")
            else:
                log.info("Bot is live in #%s — press Ctrl+C to stop.", self.channel)

        self.events.emit("started", self)
        log.info("InteractiveTwitchChat v%s ready (%s)",
                 _version(), "simulation" if self.simulating else "live")

    def attach_simulator(self, simulator: "ChatSimulator") -> None:
        """Mark the bot as simulated before :meth:`run` starts."""
        self.simulating = True
        self._simulator = simulator

    async def _on_chat_connect(self) -> None:
        log.info("Chat connected to #%s", self.channel)
        self.events.emit("chat_connected", self)

    async def _on_chat_disconnect(self) -> None:
        self.events.emit("chat_disconnected", self)

    async def stop(self) -> None:
        """Ask the bot to shut down (safe to call from anywhere)."""
        self._stop_event.set()

    async def _shutdown(self) -> None:
        if self._closed:
            return
        self._closed = True
        log.info("Shutting down...")

        if self._simulator is not None:
            await self._simulator.stop()

        if self.chat:
            await self.chat.stop()
        if self.active_raffle:
            await self.active_raffle.stop_timer()
        if self.active_poll:
            await self.active_poll.stop_timer()

        await self.media.stop()
        await self.overlay.stop()
        await self.obs.disconnect()
        await self.api.close()
        self.events.emit("stopped", self)
        log.info("Goodbye")

    # ------------------------------------------------------------------
    # Rules loading
    # ------------------------------------------------------------------
    async def load_rules(self, path: str | Path) -> None:
        """Import a ``rules.py`` file and call its ``setup(bot)`` function.

        A module-level ``RULES`` iterable of ``(trigger, action)`` pairs is also
        accepted for simple setups.
        """
        path = Path(path).expanduser()
        if not path.is_file():
            log.warning("Rules file not found: %s (running with no custom rules)", path)
            return

        module_name = f"itc_user_rules_{abs(hash(path.resolve()))}"
        spec = importlib.util.spec_from_file_location(module_name, path)
        if spec is None or spec.loader is None:
            raise RuntimeError(f"Could not load rules from {path}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)

        setup = getattr(module, "setup", None)
        if setup is not None:
            result = setup(self)
            if result is not None and hasattr(result, "__await__"):
                await result
            log.info("Loaded rules from %s via setup(bot)", path)
            return

        rules = getattr(module, "RULES", None)
        if rules:
            for trigger, action in rules:
                self.rules.add(trigger, action)
            log.info("Loaded %d rule(s) from %s", len(rules), path)
            return

        log.warning("Rules file %s has no setup(bot) function or RULES list.", path)

    def stats(self) -> dict[str, Any]:
        return {
            "messages": self.message_count,
            "uptime": round(self.uptime, 1),
            "obs_connected": self.obs.connected,
            "overlay_started": self.overlay.started,
            "overlay_clients": len(self.overlay._clients),
            "media_queue": self.media.size,
            "rules": len(self.rules.rules),
            "raffle_active": bool(self.active_raffle and self.active_raffle.active),
            "poll_active": bool(self.active_poll and self.active_poll.active),
            "simulating": self.simulating,
        }


def _version() -> str:
    from . import __version__

    return __version__
