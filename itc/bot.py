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
from .ai import AIClient, AISettings
from .bridges import BridgeServer
from .chat import TwitchChat
from .config import Config
from .dicts import DictStore
from .events import ChatMessage, EventBus
from .games import Poll, Raffle
from .media import MediaItem, MediaQueue
from .obs import OBSController
from .overlay import OverlayServer
from .profiles import ProfileStore
from .rules import RuleBook
from .speech import SpeechListener
from .twitch_events import EventSubClient
from .tts import Speaker
from .twitch_api import TwitchAPI

if TYPE_CHECKING:  # pragma: no cover
    from .simulate import ChatSimulator

log = logging.getLogger(__name__)


def _ai_settings(config: Config) -> AISettings:
    """Merge ``ai.json`` (keys/endpoint) with the non-secret config values."""
    base_dir = getattr(config, "base_dir", None)
    settings_path = Path(base_dir) / "ai.json" if base_dir else None
    settings = AISettings.from_file(settings_path)
    ai = getattr(config, "ai", None)
    if ai is not None:
        if getattr(ai, "provider", ""):
            settings.provider = str(ai.provider)
        if getattr(ai, "model", ""):
            settings.model = str(ai.model)
        if getattr(ai, "base_url", ""):
            settings.base_url = str(ai.base_url)
        if getattr(ai, "timeout", 0):
            settings.timeout = float(ai.timeout)
        if getattr(ai, "max_tokens", 0):
            settings.max_tokens = int(ai.max_tokens)
    settings.provider = settings.provider.strip().lower() or "auto"
    return settings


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
        self.bridge = BridgeServer(self, config.bridge)
        self.media = MediaQueue(self)
        self.speech = SpeechListener(self, config.speech)
        self.twitch_events = EventSubClient(self, self.api, config.eventsub)
        self.ai_enabled = bool(getattr(config.ai, "enabled", False))
        self.ai = AIClient(_ai_settings(config))
        self.speaker = Speaker(
            voice=config.tts.voice, rate=config.tts.rate,
            max_chars=config.tts.max_chars,
            engine=getattr(config.tts, "engine", "auto"),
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

        # Per-viewer profiles (points, deaths, custom stats).  Studio swaps in
        # a file-backed store; plain library use gets a temporary one.  The
        # owner flag keeps the bot from closing a store it merely borrowed.
        self.profiles = ProfileStore()
        self._owns_profiles = True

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
        ok = await self.api.ban(user, reason=reason, duration=duration,
                                user_id=user_id)
        self._emit_moderation("timeout" if duration else "ban", user, ok,
                              reason=reason, duration=duration)
        return ok

    async def unban(self, user: str) -> bool:
        if not self.api.broadcaster_id and not self.api.dry_run:
            await self.api.get_broadcaster_id(self.channel)
        ok = await self.api.unban(user)
        self._emit_moderation("unban", user, ok)
        return ok

    async def delete_message(self, message_id: str) -> bool:
        ok = await self.api.delete_message(message_id)
        self._emit_moderation("delete", message_id, ok)
        return ok

    async def announce(self, text: str, color: str = "primary") -> bool:
        ok = await self.api.announce(text, color=color)
        self._emit_moderation("announce", "", ok, text=text)
        return ok

    async def shoutout(self, user: str) -> bool:
        if not self.api.broadcaster_id and not self.api.dry_run:
            await self.api.get_broadcaster_id(self.channel)
        ok = await self.api.shoutout(user)
        self._emit_moderation("shoutout", user, ok)
        return ok

    def _emit_moderation(self, action: str, user: str, ok: bool, **extra: Any) -> None:
        """Surface moderation calls in the Studio dashboard feed."""
        data = {"action": action, "user": user or "", "ok": bool(ok),
                "dry_run": bool(getattr(self.api, "dry_run", False))}
        data.update({k: v for k, v in extra.items() if v not in (None, "")})
        self.events.emit("moderation", data)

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

        if message.source == "chat" and message.user_login:
            try:
                self.profiles.record_message(
                    message.user_login, message.display_name)
            except Exception:
                log.exception("Could not record the viewer profile")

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

        # Chat commands are only handled for real chat.  A speech phrase or a
        # game event must not be able to trigger a moderation command.
        if message.source == "chat":
            try:
                await self.commands.handle(message)
            except Exception:
                log.exception("Command handling failed")

    async def feed_event(self, source: str, name: str, *, user: str = "",
                         value: Any = None, data: dict[str, Any] | None = None,
                         ) -> ChatMessage:
        """Inject a non-chat event into the same rule pipeline as chat.

        The bridge, speech listener and EventSub client all use this, so one
        condition set can mix chat, microphone and Twitch events.
        """
        login = (user or source).lower().lstrip("@")
        message = ChatMessage(
            channel=self.channel,
            user_login=login,
            display_name=user or source,
            content="" if value is None else str(value),
            source=source,
            event_name=str(name),
            event_value=value,
            event_data=dict(data or {}),
        )
        await self.handle_message(message)
        return message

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
        if self.config.bridge.enabled:
            try:
                await self.bridge.start()
            except Exception:
                log.exception("Game bridge failed to start")
        if self.config.speech.enabled:
            try:
                await self.speech.start()
            except Exception:
                log.exception("Speech listener failed to start")
        if self.config.eventsub.enabled:
            try:
                await self.twitch_events.start()
            except Exception:
                log.exception("Twitch EventSub failed to start")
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

        await self.bridge.stop()
        await self.speaker.close()
        await self.speech.stop()
        await self.twitch_events.stop()
        await self.media.stop()
        await self.overlay.stop()
        await self.obs.disconnect()
        await self.api.close()
        if self._owns_profiles:
            try:
                self.profiles.close()
            except Exception:  # pragma: no cover - defensive
                log.exception("Could not close the profile store")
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
