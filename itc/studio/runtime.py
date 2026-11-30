"""Long-lived Studio service: bot lifecycle, logging, program compilation."""

from __future__ import annotations

import asyncio
import json
import logging
import logging.handlers
import os
import re
import subprocess
import sys
import tempfile
import time
from collections import deque
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote

from .. import __version__
from ..ai import AIClient, AIError
from ..bot import InteractiveBot, _ai_settings
from ..config import Config, ConfigError
from ..dicts import DictStore
from ..events import ChatMessage
from ..media import guess_kind
from ..obs import OBSController, discover_obs_settings
from ..overlay import OverlayServer
from ..profiles import ProfileStore
from ..simulate import ChatSimulator
from . import VERSION
from .agent import (AGENT_SYSTEM, agent_prompt, parse_agent_reply,
                    plan_to_workspace)
from .compiler import CompiledProgram, compile_program
from .config_store import (
    config_to_dict,
    has_program,
    load_code,
    load_config,
    load_program,
    load_ui,
    save_code,
    save_config,
    save_program,
    save_ui,
)
from .defaults import empty_workspace, starter_workspace
from .dsl import EXAMPLES, STARTER_CODE, compile_dsl
from .external import open_url
from .paths import overlay_assets_dir
from .presets import presets_payload

log = logging.getLogger(__name__)

MAX_LOG_LINES = 800
MAX_EVENT_FEED = 200


@dataclass
class BotSession:
    bot: InteractiveBot
    task: asyncio.Task[Any]
    mode: str
    config: Config
    simulator: ChatSimulator | None = None
    started_at: float = field(default_factory=time.time)
    finished_at: float = 0.0
    error: str = ""
    sim_messages: int = 1000
    sim_delay: float = 0.03

    @property
    def running(self) -> bool:
        return not self.task.done()


class StudioLogHandler(logging.Handler):
    def __init__(self, runtime: "StudioRuntime") -> None:
        super().__init__(level=logging.INFO)
        self.runtime = runtime

    def emit(self, record: logging.LogRecord) -> None:
        try:
            message = record.getMessage()
        except Exception:
            message = str(record.msg)
        if len(message) > 4000:
            message = message[:4000] + "..."
        entry = {
            "time": datetime.fromtimestamp(record.created).strftime("%H:%M:%S"),
            "level": record.levelname,
            "logger": record.name,
            "message": message,
        }
        self.runtime.push_log_threadsafe(entry)


class StudioRuntime:
    def __init__(self, data_dir: Path) -> None:
        self.data_dir = Path(data_dir)
        self.loop: asyncio.AbstractEventLoop | None = None
        self.clients: set[asyncio.Queue[dict[str, Any]]] = set()
        self.log_buffer: deque[dict[str, Any]] = deque(maxlen=MAX_LOG_LINES)
        self.feed: deque[dict[str, Any]] = deque(maxlen=MAX_EVENT_FEED)
        self.ui: dict[str, Any] = load_ui(self.data_dir)
        self.config: Config = load_config(self.data_dir)
        if not has_program(self.data_dir):
            save_program(self.data_dir, starter_workspace())
        # Dictionaries are shared by the preview bot, the live bot and the
        # dashboard.  Writes are flushed by the state loop instead of on every
        # chat message, which keeps busy channels cheap.
        self.dict_store = DictStore(self.data_dir / "dicts.json", autosave=False)
        # Viewer profiles live in SQLite; the preview and live bots share one
        # store so the dashboard always shows the same numbers.
        self.profile_store = ProfileStore(self.data_dir / "profiles.db")
        if not self.profile_store.persistent:
            log.warning("Viewer profiles are temporary this session: %s",
                        self.profile_store.error or "database unavailable")
        self.rules_enabled = bool(self.ui.get("rulesEnabled", True))
        self.disabled_rules: set[str] = {
            str(name) for name in (self.ui.get("disabledRules") or [])
        }
        # Cumulative fire counts per rule key, kept across sessions so the
        # dashboard shows a stable total instead of resetting on every start.
        self.rule_fires: dict[str, int] = {
            str(key): int(value)
            for key, value in (self.ui.get("ruleFires") or {}).items()
            if isinstance(value, (int, float))
        }
        self.session: BotSession | None = None
        self.preview_bot: InteractiveBot | None = None
        self.program: CompiledProgram | None = None
        self.program_issue_dicts: list[dict[str, Any]] = []
        self.program_rule_count = 0
        self.program_saved_at = 0.0
        self.program_mode = "blocks"
        self.code_saved_at = 0.0
        self.last_error = ""
        self.state_task: asyncio.Task[Any] | None = None
        self._started_event = asyncio.Event()
        self._log_handler: StudioLogHandler | None = None
        self._file_handler: logging.Handler | None = None
        self.log_file: Path | None = None
        self.on_quit: Callable[[], None] | None = None
        self._shutting_down = False
        # Overlay running for the dashboard test buttons even when the bot is
        # stopped.  The live bot has its own OverlayServer; this one is only
        # used when no bot owns the port.
        self.test_overlay: OverlayServer | None = None

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    async def start(self) -> None:
        self.loop = asyncio.get_running_loop()
        self._configure_logging()
        # Compile once so the dashboard has rule info before the bot starts.
        try:
            program = load_program(self.data_dir)
            self.program_mode = _program_mode(program)
            self.program = self._compile_saved(program)
            self._remember_program(self.program, program)
        except Exception:
            log.exception("Could not compile the saved program at startup")
        log.info("Studio ready (version %s)", VERSION)

    async def shutdown(self) -> None:
        self._shutting_down = True
        await self.stop_bot()
        await self.stop_test_overlay()
        self.dict_store.flush()
        self.profile_store.close()
        if self.state_task:
            self.state_task.cancel()
            await asyncio.gather(self.state_task, return_exceptions=True)
            self.state_task = None
        for queue in list(self.clients):
            try:
                queue.put_nowait({"type": "bye"})
            except asyncio.QueueFull:
                pass
        self.clients.clear()
        if self._log_handler:
            logging.getLogger().removeHandler(self._log_handler)
            self._log_handler = None
        if self._file_handler:
            logging.getLogger().removeHandler(self._file_handler)
            self._file_handler.close()
            self._file_handler = None
        log.info("Studio stopped")

    def request_quit(self) -> None:
        if self.on_quit:
            try:
                self.on_quit()
            except Exception:
                log.exception("Quit callback failed")

    # ------------------------------------------------------------------
    # Logging / events
    # ------------------------------------------------------------------
    def _configure_logging(self) -> None:
        root = logging.getLogger()
        root.setLevel(logging.INFO)
        if self._log_handler is None:
            self._log_handler = StudioLogHandler(self)
            root.addHandler(self._log_handler)
        candidates = [self.data_dir / "logs" / "studio.log"]
        try:
            candidates.append(
                Path(tempfile.gettempdir()) / "InteractiveTwitchChat" / "studio.log"
            )
        except Exception:  # noqa: BLE001 - temp folder is best effort
            pass
        if self._file_handler is None:
            for log_file in candidates:
                try:
                    log_file.parent.mkdir(parents=True, exist_ok=True)
                    self._file_handler = logging.handlers.RotatingFileHandler(
                        log_file, maxBytes=2_000_000, backupCount=3,
                        encoding="utf-8",
                    )
                    self._file_handler.setFormatter(logging.Formatter(
                        "%(asctime)s %(levelname)-7s %(name)s: %(message)s"
                    ))
                    root.addHandler(self._file_handler)
                    self.log_file = log_file
                    break
                except OSError:
                    self._file_handler = None
                    continue
            if self._file_handler is None:
                log.error("Could not open the Studio log file; "
                          "continuing without one")
        if not getattr(sys, "frozen", False) and sys.stderr and sys.stderr.isatty():
            has_console = any(
                isinstance(h, logging.StreamHandler)
                and not isinstance(h, logging.FileHandler)
                for h in root.handlers
            )
            if not has_console:
                console = logging.StreamHandler(sys.stderr)
                console.setFormatter(logging.Formatter(
                    "%(asctime)s %(levelname)-7s %(name)s: %(message)s",
                    datefmt="%H:%M:%S",
                ))
                root.addHandler(console)
        logging.getLogger("aiohttp.access").setLevel(logging.WARNING)
        logging.getLogger("asyncio").setLevel(logging.WARNING)

    def push_log_threadsafe(self, entry: dict[str, Any]) -> None:
        if self.loop is None or not self.loop.is_running():
            self.log_buffer.append(entry)
            return
        try:
            self.loop.call_soon_threadsafe(self._push_log, entry)
        except RuntimeError:
            pass

    def _push_log(self, entry: dict[str, Any]) -> None:
        self.log_buffer.append(entry)
        self._broadcast("log", entry=entry)

    def _broadcast(self, kind: str, **payload: Any) -> None:
        if not self.clients:
            return
        message = {"type": kind, **payload}
        dead = []
        for queue in list(self.clients):
            try:
                queue.put_nowait(message)
            except asyncio.QueueFull:
                dead.append(queue)
        for queue in dead:
            self.clients.discard(queue)

    def _feed(self, kind: str, **payload: Any) -> None:
        entry = {"type": kind, "time": datetime.now().strftime("%H:%M:%S"), **payload}
        self.feed.append(entry)
        self._broadcast("feed", entry=entry)

    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=500)
        self.clients.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[dict[str, Any]]) -> None:
        self.clients.discard(queue)

    # ------------------------------------------------------------------
    # State
    # ------------------------------------------------------------------
    def state(self) -> dict[str, Any]:
        session = self.session
        running = bool(session and session.running)
        bot = session.bot if session else None
        cfg = session.config if session else self.config
        chat_connected = bool(bot and bot.chat and bot.chat.connected)
        stats = bot.stats() if bot else {}
        return {
            "app": {
                "name": "InteractiveTwitchChat",
                "version": __version__,
                "studioVersion": VERSION,
                "dataDir": str(self.data_dir),
                "mediaDir": str(self.data_dir / "media"),
                "overlayAssets": str(overlay_assets_dir()),
                "frozen": bool(getattr(sys, "frozen", False)),
                "profilesPersistent": bool(self.profile_store.persistent),
                "profilesError": self.profile_store.error,
            },
            "ui": dict(self.ui),
            "bot": {
                "running": running,
                "mode": session.mode if running else "",
                "simulationRunning": bool(running and session and session.mode == "simulate"),
                "chatConnected": chat_connected,
                "chatName": (bot.chat.nickname if bot and bot.chat else ""),
                "obsConnected": bool(bot and bot.obs.connected),
                "overlayStarted": bool((bot and bot.overlay.started)
                                       or (self.test_overlay
                                           and self.test_overlay.started)),
                "overlayTestRunning": bool(self.test_overlay
                                           and self.test_overlay.started),
                "overlayClients": int(stats.get("overlay_clients", 0))
                + (len(self.test_overlay._clients) if self.test_overlay else 0),
                "messages": int(stats.get("messages", 0)),
                "uptime": float(stats.get("uptime", 0)),
                "rules": int(stats.get("rules", 0)),
                "mediaQueue": int(stats.get("media_queue", 0)),
                "raffleActive": bool(stats.get("raffle_active")),
                "pollActive": bool(stats.get("poll_active")),
                "error": session.error if session else "",
                "startedAt": session.started_at if session else 0,
            },
            "config": {
                "channel": cfg.channel,
                "botUsername": cfg.twitch.bot_username,
                "hasToken": bool(cfg.twitch.oauth_token),
                "hasHelix": cfg.twitch.has_helix,
                "dryRun": cfg.dry_run,
                "obsEnabled": cfg.obs.enabled,
                "overlayEnabled": cfg.overlay.enabled,
                "overlayUrl": cfg.overlay.base_url,
                "obsUrl": cfg.obs.url,
                "prefix": cfg.commands.prefix,
                "ttsEnabled": cfg.tts.enabled,
            },
            "program": {
                "ruleCount": self.program_rule_count,
                "issues": self.program_issue_dicts,
                "savedAt": self.program_saved_at,
                "mode": self.program_mode,
                "codeSavedAt": self.code_saved_at,
                "hasCode": bool(self.code_saved_at),
            },
            "rules": self._rule_rows(),
            "rulesEnabled": bool(self.rules_enabled),
            "dicts": self.dict_store.summary(),
            "ai": self.ai_status(),
            "features": {
                "nativeWindow": bool(os.environ.get("ITC_NATIVE_WINDOW") == "1"),
            },
        }

    def _rule_rows(self) -> list[dict[str, Any]]:
        """Rules of the live bot, or of the saved program while stopped."""
        session = self.session
        running = session is not None and session.running
        if running:
            rules = session.bot.rules.rules
        elif self.program is not None:
            rules = self.program.rules
        else:
            rules = []
        keys = _rule_keys(rules)
        rows: list[dict[str, Any]] = []
        for rule, key in zip(rules, keys):
            metadata = getattr(rule, "metadata", {}) or {}
            name = getattr(rule, "name", "")
            session_fires = int(getattr(rule, "fires", 0)) if running else 0
            rows.append({
                "key": key,
                "name": name,
                "enabled": bool(getattr(rule, "enabled", True))
                and not self._rule_disabled(key, name),
                "fires": int(self.rule_fires.get(key, 0)) + session_fires,
                "id": str(metadata.get("block_id", "")),
                "line": int(metadata.get("line", 0) or 0),
            })
        return rows

    def _rule_disabled(self, key: str, name: str) -> bool:
        # Plain names are the pre-key format; keep honouring them so an old
        # ui.json still disables the rule the user turned off.
        return key in self.disabled_rules or name in self.disabled_rules

    def _apply_rule_preferences(self, rulebook: Any) -> None:
        """Re-apply the dashboard's per-rule on/off choices after a reload."""
        rules = list(getattr(rulebook, "rules", []))
        for rule, key in zip(rules, _rule_keys(rules)):
            rule.enabled = not self._rule_disabled(key, str(getattr(rule, "name", "")))

    def _commit_rule_fires(self, rules: Any) -> None:
        """Fold a rule set's session counters into the persistent totals."""
        rules = list(rules or [])
        changed = False
        for rule, key in zip(rules, _rule_keys(rules)):
            if getattr(rule, "_fires_committed", False):
                continue
            fired = int(getattr(rule, "fires", 0))
            if fired > 0:
                self.rule_fires[key] = int(self.rule_fires.get(key, 0)) + fired
                changed = True
            rule._fires_committed = True
        if changed:
            self._persist_rule_prefs()

    def _apply_compiled(self, compiled: CompiledProgram, *,
                        source: str = "program") -> bool:
        """Apply every *valid* rule, even when another rule has an error.

        A single typo used to disable the whole tab (and left deleted rules
        running on the live bot).  Compilation already returns one Rule per
        valid entry, so we use that partial result directly.
        """
        session = self.session
        if session is None or not session.running:
            return True
        self._commit_rule_fires(session.bot.rules.rules)
        session.bot.rules.replace(list(compiled.rules))
        self._apply_rule_preferences(session.bot.rules)
        if compiled.has_errors:
            log.warning(
                "%s saved with %d error(s); applied the %d valid rule(s).",
                source, len(compiled.errors), len(compiled.rules),
            )
        else:
            log.info("Applied %d %s rule(s) to the running bot.",
                     len(compiled.rules), source)
        return True

    async def state_loop(self) -> None:
        while not self._shutting_down:
            await asyncio.sleep(2.0)
            self.dict_store.flush()
            self._broadcast("state", state=self.state())

    # ------------------------------------------------------------------
    # Bot lifecycle
    # ------------------------------------------------------------------
    async def start_bot(self, mode: str = "live", *, messages: int = 1000,
                        delay: float = 0.03) -> dict[str, Any]:
        if mode not in ("live", "simulate"):
            return {"ok": False, "error": "Unknown mode."}
        if self.session and self.session.running:
            await self.stop_bot()
        # The bot owns the overlay port; stop the dashboard test overlay first.
        await self.stop_test_overlay()

        config = load_config(self.data_dir)
        if mode == "live":
            try:
                config.twitch.validate()
            except ConfigError as exc:
                self.last_error = str(exc)
                return {"ok": False, "error": str(exc), "code": "config"}
        else:
            config.dry_run = True

        bot = self._new_bot(config)
        bot.rules_enabled = self.rules_enabled
        program = load_program(self.data_dir)
        self.program_mode = _program_mode(program)
        compiled = self._compile_saved(program, bot)
        self._remember_program(compiled, program)
        bot.rules.replace(compiled.rules)
        self._apply_rule_preferences(bot.rules)
        if compiled.has_errors:
            log.warning(
                "Program has %d error(s); loaded the %d valid rule(s).",
                len(compiled.errors), len(compiled.rules),
            )
        else:
            log.info("Loaded %d rule(s) from the %s program.",
                     len(compiled.rules), self.program_mode)

        self._attach_events(bot)
        simulator = None
        if mode == "simulate":
            simulator = ChatSimulator(
                bot, count=max(1, messages), delay=max(0.0, delay),
                keep_alive=True,
            )

        self._started_event = asyncio.Event()
        task = asyncio.create_task(self._run_bot(bot, simulator), name="studio-bot")
        session = BotSession(
            bot=bot, task=task, mode=mode, config=config, simulator=simulator,
            sim_messages=max(1, messages), sim_delay=max(0.0, delay),
        )
        self.session = session
        if self.state_task is None or self.state_task.done():
            self.state_task = asyncio.create_task(self.state_loop(), name="studio-state")
        self._broadcast("state", state=self.state())

        wait_task = asyncio.create_task(self._started_event.wait())
        try:
            done, _ = await asyncio.wait(
                {task, wait_task}, timeout=10.0,
                return_when=asyncio.FIRST_COMPLETED,
            )
        finally:
            if not wait_task.done():
                wait_task.cancel()
                await asyncio.gather(wait_task, return_exceptions=True)

        if task in done:
            error = ""
            try:
                task.result()
            except Exception as exc:  # noqa: BLE001
                error = str(exc) or exc.__class__.__name__
            session.error = error or "Bot stopped during startup."
            self.last_error = session.error
            log.error("Bot failed to start: %s", session.error)
            self._feed("error", text=session.error)
            return {"ok": False, "error": session.error, "state": self.state()}

        if not self._started_event.is_set():
            log.warning("Bot startup is taking longer than expected; continuing.")

        self._feed("notice", text="Simulation started" if mode == "simulate"
                   else f"Connected to #{config.channel}")
        return {"ok": True, "state": self.state()}

    async def _run_bot(self, bot: InteractiveBot,
                       simulator: ChatSimulator | None) -> None:
        try:
            await bot.run(simulator)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            log.exception("Bot stopped with an error")
            if self.session:
                self.session.error = str(exc) or exc.__class__.__name__
            self.last_error = str(exc) or exc.__class__.__name__
            self._feed("error", text=self.last_error)
        finally:
            if self.session:
                self.session.finished_at = time.time()
            self._broadcast("state", state=self.state())

    async def stop_bot(self) -> dict[str, Any]:
        session = self.session
        if session is None:
            return {"ok": True, "state": self.state()}
        log.info("Stopping the bot...")
        try:
            await session.bot.stop()
        except Exception:
            log.exception("Bot stop failed")
        try:
            await asyncio.wait_for(asyncio.shield(session.task), timeout=8)
        except (asyncio.TimeoutError, asyncio.CancelledError):
            session.task.cancel()
            await asyncio.gather(session.task, return_exceptions=True)
        except Exception:
            log.exception("Bot task ended with an error")
        self._commit_rule_fires(getattr(session.bot.rules, "rules", []))
        self.session = None
        if self.state_task:
            self.state_task.cancel()
            await asyncio.gather(self.state_task, return_exceptions=True)
            self.state_task = None
        self._feed("notice", text="Bot stopped")
        self._broadcast("state", state=self.state())
        return {"ok": True, "state": self.state()}

    # ------------------------------------------------------------------
    # Bot events -> UI
    # ------------------------------------------------------------------
    def _attach_events(self, bot: InteractiveBot) -> None:
        events = bot.events

        def on_started(_payload: Any) -> None:
            self._started_event.set()

        def on_message(message: ChatMessage) -> None:
            self._feed(
                "chat",
                user=message.display_name or message.user_login,
                login=message.user_login,
                text=message.content,
                color=message.color,
                mod=message.is_mod,
                broadcaster=message.is_broadcaster,
                vip=message.is_vip,
                subscriber=message.is_subscriber,
                at=message.timestamp.isoformat(timespec="seconds"),
            )

        def on_bot_message(text: str) -> None:
            self._feed("bot", text=str(text))

        def on_rule_fired(payload: Any) -> None:
            try:
                rule, message = payload
            except (TypeError, ValueError):
                return
            self._feed(
                "rule",
                name=getattr(rule, "name", ""),
                user=getattr(message, "display_name", ""),
                text=getattr(message, "content", ""),
            )

        def on_rule_error(rule: Any) -> None:
            self._feed("error",
                       text=f"Rule failed: {getattr(rule, 'name', 'rule')}")

        def on_chat_connected(_payload: Any) -> None:
            self._feed("notice", text="Twitch chat connected")
            self._broadcast("state", state=self.state())

        def on_chat_disconnected(_payload: Any) -> None:
            self._feed("notice", text="Twitch chat disconnected; reconnecting")
            self._broadcast("state", state=self.state())

        def on_moderation(data: Any) -> None:
            if not isinstance(data, dict):
                return
            self._feed(
                "moderation",
                action=str(data.get("action", "")),
                user=str(data.get("user", "")),
                ok=bool(data.get("ok", False)),
                duration=data.get("duration"),
                reason=str(data.get("reason", "")),
                text=str(data.get("text", "")),
                dry_run=bool(data.get("dry_run", False)),
            )

        def on_media(item: Any) -> None:
            if isinstance(item, (list, tuple)):
                item = item[0] if item else None
            path = getattr(item, "path", "")
            if path:
                self._feed("media", text=f"{getattr(item, 'title', '') or path}")

        events.on("started", on_started)
        events.on("message", on_message)
        events.on("bot_message", on_bot_message)
        events.on("rule_fired", on_rule_fired)
        events.on("rule_error", on_rule_error)
        events.on("chat_connected", on_chat_connected)
        events.on("chat_disconnected", on_chat_disconnected)
        events.on("media_queued", on_media)
        events.on("media_started", on_media)
        events.on("moderation", on_moderation)

    # ------------------------------------------------------------------
    # Program
    # ------------------------------------------------------------------
    def _new_bot(self, config: Config) -> InteractiveBot:
        """Create a bot wired to the Studio's shared dictionaries."""
        bot = InteractiveBot(config)
        bot.vars = {}
        bot.dicts = self.dict_store
        bot.profiles = self.profile_store
        bot._owns_profiles = False
        return bot

    def _compiler_bot(self) -> InteractiveBot:
        session = self.session
        if session is not None and session.running:
            return session.bot
        if self.preview_bot is None:
            self.preview_bot = self._new_bot(self.config)
        return self.preview_bot

    def _compile(self, program: dict[str, Any]) -> CompiledProgram:
        return compile_program(self._compiler_bot(), program)

    def _compile_code(self, source: str,
                      bot: InteractiveBot | None = None) -> CompiledProgram:
        return compile_dsl(bot or self._compiler_bot(), source)

    def _compile_saved(self, program: dict[str, Any],
                       bot: InteractiveBot | None = None) -> CompiledProgram:
        if _program_mode(program) == "dsl":
            return self._compile_code(load_code(self.data_dir), bot)
        return compile_program(bot or self._compiler_bot(), program)

    def _remember_program(self, compiled: CompiledProgram,
                          program: dict[str, Any]) -> None:
        self.program_issue_dicts = [i.to_dict() for i in compiled.issues]
        self.program_rule_count = len(compiled.rules)
        # Keep the dashboard in sync with the saved source even while the bot is
        # stopped.  Without this stale rules stayed visible after deletion.
        self.program = compiled
        try:
            self.program_saved_at = os.path.getmtime(
                self.data_dir / "program.json"
            )
        except OSError:
            self.program_saved_at = time.time()
        try:
            self.code_saved_at = os.path.getmtime(self.data_dir / "code.itc")
        except OSError:
            self.code_saved_at = 0.0

    def get_program(self) -> dict[str, Any]:
        """Return the saved program, with the block copy kept in sync.

        The Code tab and the Editor tab share one project.  When the active
        mode is the Simple language, the block workspace is regenerated from
        that source so opening the Editor never shows an older, unrelated
        program (and never overwrites the active rules by accident).
        """
        program = load_program(self.data_dir)
        if _program_mode(program) == "dsl":
            try:
                from .blockify import program_to_workspace
                compiled = self._compile_code(load_code(self.data_dir))
                program["workspace"] = program_to_workspace(compiled)
            except Exception:  # noqa: BLE001
                log.exception("Could not build a block preview of the code")
        return program

    def _storage_failure(self, exc: OSError) -> dict[str, Any]:
        """Report a failed write instead of letting aiohttp return a 500."""
        log.error("Could not write Studio files in %s: %s", self.data_dir, exc)
        return {
            "ok": False,
            "error": str(exc) or exc.__class__.__name__,
            "code": "storage",
            "dataDir": str(self.data_dir),
            "issues": [],
            "ruleCount": 0,
            "applied": False,
        }

    async def save_program_workspace(self, workspace: dict[str, Any],
                                     *, apply: bool = True) -> dict[str, Any]:
        package = workspace if isinstance(workspace, dict) else {}
        if "workspace" not in package and "blocks" in package:
            package = {"workspace": package,
                       "meta": {"format": "itc-studio", "version": 1}}
        meta = dict(package.get("meta") or {})
        meta.setdefault("format", "itc-studio")
        meta.setdefault("version", 1)
        meta["mode"] = "blocks"
        package["meta"] = meta

        # The Editor receives a block preview of the Code program.  If that
        # preview is written back unchanged (a stray change event, or the tab
        # being opened), keep the Code program active instead of silently
        # switching modes and replacing its rules with a stale copy.
        current = load_program(self.data_dir)
        if _program_mode(current) == "dsl" and _same_workspace(
            current.get("workspace"), package.get("workspace")
        ):
            compiled = self._compile_saved(current)
            self.program_mode = "dsl"
            self._remember_program(compiled, current)
            result = compiled.to_dict()
            result.update({"ok": True, "applied": True, "mode": "dsl"})
            return result
        try:
            compiled = self._compile(package)
        except Exception as exc:  # noqa: BLE001
            log.exception("Compilation crashed")
            return {"ok": False, "error": str(exc), "issues": [],
                    "ruleCount": 0, "applied": False}

        try:
            save_program(self.data_dir, package)
        except OSError as exc:
            return self._storage_failure(exc)
        self.program_mode = "blocks"
        self._remember_program(compiled, package)

        applied = False
        if apply:
            applied = self._apply_compiled(compiled, source="program")
        self._broadcast("state", state=self.state())
        result = compiled.to_dict()
        result["ok"] = True
        result["applied"] = applied
        return result

    def validate_program_workspace(self, workspace: dict[str, Any]) -> dict[str, Any]:
        try:
            compiled = self._compile(workspace)
        except Exception as exc:  # noqa: BLE001
            log.exception("Compilation crashed")
            return {"ok": False, "error": str(exc), "issues": [],
                    "ruleCount": 0}
        return compiled.to_dict()

    # ------------------------------------------------------------------
    # Simple language ("code") editor
    # ------------------------------------------------------------------
    def get_code(self) -> dict[str, Any]:
        source = load_code(self.data_dir)
        return {
            "ok": True,
            "source": source,
            "exists": bool(source),
            "starter": STARTER_CODE,
            "examples": EXAMPLES,
            "mode": self.program_mode,
        }

    def validate_code_source(self, source: str) -> dict[str, Any]:
        try:
            compiled = self._compile_code(source)
        except Exception as exc:  # noqa: BLE001
            log.exception("Code compilation crashed")
            return {"ok": False, "error": str(exc), "issues": [],
                    "ruleCount": 0}
        return compiled.to_dict()

    async def save_code_source(self, source: str, *, apply: bool = True
                               ) -> dict[str, Any]:
        source = source if isinstance(source, str) else ""
        try:
            compiled = self._compile_code(source)
        except Exception as exc:  # noqa: BLE001
            log.exception("Code compilation crashed")
            return {"ok": False, "error": str(exc), "issues": [],
                    "ruleCount": 0, "applied": False}

        program = load_program(self.data_dir)
        meta = dict(program.get("meta") or {})
        meta.setdefault("format", "itc-studio")
        meta.setdefault("version", 1)
        meta["mode"] = "dsl"
        program["meta"] = meta
        try:
            from .blockify import program_to_workspace
            program["workspace"] = program_to_workspace(compiled)
        except Exception:  # noqa: BLE001
            log.exception("Could not mirror the code into the block workspace")
        try:
            save_code(self.data_dir, source)
            save_program(self.data_dir, program)
        except OSError as exc:
            return self._storage_failure(exc)
        self.program_mode = "dsl"
        self._remember_program(compiled, program)

        applied = False
        if apply:
            applied = self._apply_compiled(compiled, source="code")
        self._broadcast("state", state=self.state())
        result = compiled.to_dict()
        result["ok"] = True
        result["applied"] = applied
        result["mode"] = "dsl"
        return result

    async def use_blocks_mode(self) -> dict[str, Any]:
        program = load_program(self.data_dir)
        meta = dict(program.get("meta") or {})
        meta["mode"] = "blocks"
        program["meta"] = meta
        try:
            save_program(self.data_dir, program)
        except OSError as exc:
            return self._storage_failure(exc)
        self.program_mode = "blocks"
        compiled = self._compile(program)
        self._remember_program(compiled, program)
        applied = self._apply_compiled(compiled, source="program")
        self._broadcast("state", state=self.state())
        result = compiled.to_dict()
        result.update({"ok": True, "applied": applied, "mode": "blocks"})
        return result

    async def test_message(self, payload: dict[str, Any]) -> dict[str, Any]:
        source = payload.get("source")
        workspace = payload.get("workspace")
        if isinstance(source, str):
            compiled = self._compile_code(source)
        else:
            program = {"workspace": workspace} if isinstance(workspace, dict) else \
                load_program(self.data_dir)
            if isinstance(workspace, dict) and "workspace" in workspace:
                program = workspace
            compiled = self._compile(program)
        content = str(payload.get("content", ""))
        login = str(payload.get("user", "test_viewer") or "test_viewer").lower()
        roles = set(payload.get("roles") or [])
        message = ChatMessage(
            channel=self.config.channel or "test",
            user_login=login,
            content=content,
            display_name=payload.get("displayName") or login,
            is_mod="moderator" in roles,
            is_broadcaster="broadcaster" in roles,
            is_vip="vip" in roles,
            is_subscriber="subscriber" in roles,
            message_id="studio-test",
        )
        matched = []
        for rule in compiled.rules:
            try:
                if await rule.trigger.check(message):
                    matched.append({"name": rule.name, "id": rule.metadata.get("block_id", "")})
            except Exception as exc:  # noqa: BLE001
                log.warning("Test trigger failed for %s: %s", rule.name, exc)
        return {
            "ok": True,
            "matched": matched,
            "checked": len(compiled.rules),
            "issues": [i.to_dict() for i in compiled.issues],
            "note": "stateful" if compiled.rules else "empty",
        }

    async def program_validate(self, workspace: dict[str, Any]) -> dict[str, Any]:
        return self.validate_program_workspace(workspace)

    # ------------------------------------------------------------------
    # AI agent
    # ------------------------------------------------------------------
    def ai_client(self) -> AIClient:
        return AIClient(_ai_settings(self.config))

    def ai_status(self) -> dict[str, Any]:
        """Public AI state - never includes keys."""
        enabled = bool(getattr(self.config.ai, "enabled", False))
        client = self.ai_client()
        provider = client.settings.resolve_provider()
        return {
            "enabled": enabled,
            "connected": bool(enabled and client.enabled),
            "provider": provider,
            "model": client.settings.resolved_model(),
        }

    async def agent_generate(self, prompt: str) -> dict[str, Any]:
        text = str(prompt or "").strip()
        if not text:
            return {"ok": False, "error": "Describe what the rule should do."}
        status = self.ai_status()
        if not status["connected"]:
            return {
                "ok": False,
                "code": "ai_not_configured",
                "error": "No existing AI: connect and approve an AI provider "
                         "in Settings first.",
                "ai": status,
            }
        client = self.ai_client()
        try:
            answer = await client.generate(
                agent_prompt(text), system=AGENT_SYSTEM,
                max_tokens=max(800, int(client.settings.max_tokens)),
            )
        except AIError as exc:
            return {"ok": False, "code": "ai_error", "error": str(exc),
                    "ai": status}
        data = parse_agent_reply(answer)
        if not data:
            return {
                "ok": False, "code": "ai_bad_reply",
                "error": "The AI did not return usable JSON. Try rephrasing.",
                "raw": answer[:1200], "ai": status,
            }
        workspace = plan_to_workspace(data.get("plan") or {})
        issues: list[dict[str, Any]] = []
        if workspace:
            compiled = compile_program(self._compiler_bot(), workspace)
            issues = [issue.to_dict() for issue in compiled.issues]
        return {
            "ok": True,
            "reply": str(data.get("reply") or ""),
            "code": str(data.get("code") or ""),
            "workspace": workspace,
            "issues": issues,
            "ai": status,
        }

    # ------------------------------------------------------------------
    # Config
    # ------------------------------------------------------------------
    def get_config(self) -> dict[str, Any]:
        return config_to_dict(self.config)

    async def update_config(self, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            self.config = save_config(self.data_dir, payload)
        except ConfigError as exc:
            return {"ok": False, "error": str(exc)}
        except OSError as exc:
            return self._storage_failure(exc)
        self.preview_bot = None
        restarted = False
        if self.session and self.session.running:
            mode = self.session.mode
            messages = self.session.sim_messages
            delay = self.session.sim_delay
            await self.stop_bot()
            result = await self.start_bot(mode, messages=messages, delay=delay)
            restarted = bool(result.get("ok"))
            self._broadcast("state", state=self.state())
            return {"ok": True, "restarted": restarted,
                    "restartError": result.get("error", ""),
                    "state": self.state()}
        self._broadcast("state", state=self.state())
        return {"ok": True, "restarted": False, "state": self.state()}

    async def update_ui(self, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            self.ui = save_ui(self.data_dir, payload)
        except OSError as exc:
            return self._storage_failure(exc)
        self._broadcast("state", state=self.state())
        return {"ok": True, "ui": self.ui}

    # ------------------------------------------------------------------
    # Dashboard: rule switches and dictionaries
    # ------------------------------------------------------------------
    def _persist_rule_prefs(self) -> None:
        try:
            self.ui = save_ui(self.data_dir, {
                "language": self.ui.get("language", "en"),
                "theme": self.ui.get("theme", "dark"),
                "sidebar": self.ui.get("sidebar", True),
                "rulesEnabled": bool(self.rules_enabled),
                "disabledRules": sorted(self.disabled_rules),
                "ruleFires": {key: int(value)
                              for key, value in self.rule_fires.items()},
            })
        except OSError:
            log.warning("Could not persist rule preferences",
                        exc_info=True)

    async def set_rules_enabled(self, enabled: bool) -> dict[str, Any]:
        """Global master switch: pause or resume rule evaluation live."""
        self.rules_enabled = bool(enabled)
        self._persist_rule_prefs()
        session = self.session
        if session is not None and session.running:
            session.bot.rules_enabled = self.rules_enabled
        text = "Rules resumed" if self.rules_enabled else "Rules paused"
        log.info(text)
        self._feed("notice", text=text)
        self._broadcast("state", state=self.state())
        return {"ok": True, "rulesEnabled": self.rules_enabled,
                "state": self.state()}

    async def set_rule_enabled(self, key: str, enabled: bool,
                               name: str = "") -> dict[str, Any]:
        """Turn a single rule on/off (persisted and applied immediately).

        ``key`` is the stable per-rule id from the dashboard (a Blockly block
        id or ``code:<name>#<index>``), so two rules sharing a name no longer
        toggle together.  ``name`` is only used for messages and legacy data.
        """
        key = str(key or name or "")
        name = str(name or key)
        if not key:
            return {"ok": False, "error": "missing rule", "state": self.state()}
        if enabled:
            self.disabled_rules.discard(key)
            self.disabled_rules.discard(name)  # legacy pre-key entry
        else:
            self.disabled_rules.add(key)
        self._persist_rule_prefs()
        session = self.session
        found = False
        if session is not None and session.running:
            rules = session.bot.rules.rules
            for rule, rule_key in zip(rules, _rule_keys(rules)):
                if rule_key == key:
                    rule.enabled = bool(enabled)
                    found = True
                    break
        if session is None or not session.running:
            found = any(row["key"] == key for row in self._rule_rows())
        log.info("Rule %r %s", name, "enabled" if enabled else "disabled")
        self._feed("notice", text=f"Rule {'enabled' if enabled else 'disabled'}: {name}")
        self._broadcast("state", state=self.state())
        return {"ok": True, "key": key, "name": name, "enabled": bool(enabled),
                "found": found, "state": self.state()}

    def get_presets(self) -> dict[str, Any]:
        return {"ok": True, "presets": presets_payload()}

    def dicts_snapshot(self) -> dict[str, Any]:
        names = self.dict_store.names()
        return {
            "ok": True,
            "summary": self.dict_store.summary(),
            "data": {name: self.dict_store.entries(name, limit=200)
                     for name in names},
        }

    async def clear_dicts(self, name: str | None = None) -> dict[str, Any]:
        removed = self.dict_store.clear(name or None)
        self.dict_store.flush()
        text = ("Dictionaries cleared" if not name
                else f"Dictionary cleared: {name}")
        self._feed("notice", text=text)
        self._broadcast("state", state=self.state())
        return {"ok": True, "removed": removed, **self.dicts_snapshot()}

    # ------------------------------------------------------------------
    # Media
    # ------------------------------------------------------------------
    def _media_root(self) -> Path:
        root = (self.data_dir / "media").resolve()
        root.mkdir(parents=True, exist_ok=True)
        return root

    def list_media(self) -> list[dict[str, Any]]:
        root = self._media_root()
        items: list[dict[str, Any]] = []
        for path in sorted(root.rglob("*")):
            if not path.is_file() or path.name.startswith("."):
                continue
            try:
                stat = path.stat()
            except OSError:
                continue
            rel = path.relative_to(root).as_posix()
            items.append({
                "name": path.name,
                "path": rel,
                "size": stat.st_size,
                "modified": int(stat.st_mtime),
                "kind": guess_kind(rel),
                "url": "/media/" + quote(rel),
            })
        return items

    def save_media(self, filename: str, data: bytes) -> dict[str, Any]:
        from .media_store import save_bytes

        root = self._media_root()
        item = save_bytes(root, filename, data)
        self._feed("media", text=f"Added {item['path']}")
        return item

    def delete_media(self, relative: str) -> bool:
        from .media_store import delete_file

        return delete_file(self._media_root(), relative)

    # ------------------------------------------------------------------
    # Misc actions
    # ------------------------------------------------------------------
    def open_data_dir(self) -> None:
        _open_path(self.data_dir)

    def open_media_dir(self) -> None:
        _open_path(self._media_root())

    async def ensure_test_overlay(self) -> tuple[OverlayServer | None, str]:
        """Return a running overlay, starting a test one if needed.

        The live bot starts its own overlay.  When no bot is running (or the
        bot was started without the overlay), the dashboard can still start an
        overlay on its own so photos, alerts and OBS can be tested before a
        real stream.
        """
        session = self.session
        bot = session.bot if session and session.running else None
        if bot is not None and bot.overlay.started:
            return bot.overlay, ""
        if self.test_overlay is not None and self.test_overlay.started:
            return self.test_overlay, ""
        try:
            config = load_config(self.data_dir)
        except ConfigError as exc:
            return None, str(exc)
        overlay = OverlayServer(config, config.assets_dir, config.media_dir)
        try:
            await overlay.start()
        except Exception as exc:  # noqa: BLE001
            log.exception("Could not start the test overlay")
            return None, str(exc) or exc.__class__.__name__
        self.test_overlay = overlay
        log.info("Test overlay started at %s", config.overlay.browser_source_url)
        self._feed("notice", text="Overlay test server started")
        return overlay, ""

    async def stop_test_overlay(self) -> None:
        overlay = self.test_overlay
        self.test_overlay = None
        if overlay is not None:
            # Never let a stuck browser-source connection delay Start/Stop.
            try:
                await asyncio.wait_for(overlay.stop(), timeout=3.0)
            except asyncio.TimeoutError:
                log.warning("Overlay server did not stop in time; continuing")

    def overlay_url(self) -> str:
        config = self.config
        try:
            config = load_config(self.data_dir)
        except ConfigError:
            pass
        return config.overlay.browser_source_url

    async def open_overlay(self, *, open_browser: bool = True) -> dict[str, Any]:
        overlay, error = await self.ensure_test_overlay()
        if overlay is None:
            return {"ok": False, "error": error}
        url = self.overlay_url()
        opened = open_url(url) if open_browser else False
        warning = ""
        if open_browser and not opened:
            warning = "The overlay is running, but no browser could be opened."
        return {"ok": True, "url": url, "clients": len(overlay._clients),
                "opened": opened, "warning": warning}

    async def test_overlay_media(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Push a sample photo, video, alert or text to the overlay."""
        overlay, error = await self.ensure_test_overlay()
        if overlay is None:
            return {"ok": False, "error": error}
        kind = str(payload.get("kind") or "alert")
        text = str(payload.get("text") or "This is a Studio test alert!")
        try:
            duration = float(payload.get("duration") or 5)
        except (TypeError, ValueError):
            duration = 5.0
        relative = str(payload.get("path") or "")
        if kind in ("image", "video"):
            if relative:
                url = "/media/" + quote(relative)
            elif kind == "image":
                url = "/assets/test-card.svg"
            else:
                return {"ok": False,
                        "error": "Choose an uploaded video in the media list first."}
            if kind == "image":
                await overlay.show_image(url, duration=duration,
                                         position="center")
            else:
                await overlay.show_media(url, kind="video",
                                         duration=duration, position="center")
        elif kind == "text":
            await overlay.show_text(text, duration=duration, position="bottom")
        elif kind == "clear":
            await overlay.clear()
        else:
            await overlay.show_alert(text, duration=duration,
                                     title=str(payload.get("title") or "Test"))
        clients = len(overlay._clients)
        self._feed("media", text=f"Overlay test: {kind} ({clients} overlay client(s))")
        return {"ok": True, "clients": clients}

    async def test_obs(self) -> dict[str, Any]:
        """Connect to OBS with the saved settings and report the result."""
        try:
            config = load_config(self.data_dir)
        except ConfigError as exc:
            return {"ok": False, "error": str(exc)}
        if not config.obs.enabled:
            return {"ok": False, "error": "OBS is disabled in Settings."}
        controller = OBSController(config.obs)
        detected: dict[str, Any] | None = None
        try:
            connected = await controller.connect()
            if not connected:
                # OBS on this PC may have a newer password than the saved one.
                # Use the credentials OBS itself stores, then keep them so the
                # running bot can reconnect without another manual edit.
                discovered = discover_obs_settings()
                if discovered and (
                        discovered["password"] != config.obs.password
                        or discovered["port"] != config.obs.port
                        or discovered["host"] != config.obs.host):
                    await controller.disconnect()
                    detected = discovered
                    controller = OBSController(replace(
                        config.obs,
                        host=discovered["host"],
                        port=discovered["port"],
                        password=discovered["password"],
                    ))
                    connected = await controller.connect()
            if not connected:
                detail = getattr(controller, "last_error", "")
                auth = bool(getattr(controller, "auth_failed", False))
                error = detail or (
                    "Could not reach OBS. Is OBS running and is "
                    "Tools > WebSocket Server enabled?"
                )
                return {"ok": False, "error": error, "detail": detail,
                        "authFailed": auth, "url": config.obs.url}
            try:
                scene = await controller.current_scene()
            except Exception:  # noqa: BLE001
                scene = ""
            note = ""
            if detected:
                try:
                    payload = config_to_dict(config)
                    payload["obs"] = {
                        **payload["obs"],
                        "host": detected["host"],
                        "port": detected["port"],
                        "password": detected["password"],
                    }
                    self.config = save_config(self.data_dir, payload)
                    config = self.config
                    self.preview_bot = None
                    note = ("OBS answered with the server settings saved by "
                            "OBS on this PC, so the Studio updated its OBS "
                            "settings. Press Save in Settings to review them.")
                    log.info("Adopted OBS WebSocket settings from OBS itself.")
                except (OSError, ConfigError) as exc:
                    log.warning("Could not save the detected OBS settings: %s",
                                exc)
                    note = ("Connected with the OBS settings found on this "
                            "PC, but they could not be saved. Check the data "
                            "folder permissions.")
            elif getattr(controller, "host_fallback", False):
                note = (f"The saved OBS host {config.obs.host} did not answer; "
                        "the connection used 127.0.0.1 instead. Update the host "
                        "in Settings to keep using it.")
            return {"ok": True, "scene": scene or "",
                    "url": config.obs.url,
                    "host": getattr(controller, "used_host", config.obs.host),
                    "hostFallback": bool(
                        getattr(controller, "host_fallback", False)),
                    "updatedSettings": bool(detected), "note": note}
        except Exception as exc:  # noqa: BLE001
            log.exception("OBS connection test failed")
            return {"ok": False, "error": str(exc) or exc.__class__.__name__}
        finally:
            await controller.disconnect()

    async def simulate_message(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Send one fake chat message from a chosen viewer (simulation only)."""
        session = self.session
        if session is None or not session.running:
            return {"ok": False,
                    "error": "Start a simulation first (Dashboard > Simulate)."}
        if session.mode != "simulate":
            return {"ok": False,
                    "error": "Test messages are only available in simulation mode."}
        text = str(payload.get("text") or "").strip()
        if not text:
            return {"ok": False, "error": "Write a message first."}
        user = str(payload.get("user") or "test_viewer").strip().lstrip("@")
        user = re.sub(r"[^A-Za-z0-9_]+", "_", user) or "test_viewer"
        role = str(payload.get("role") or "viewer")
        message = ChatMessage(
            channel=session.bot.channel,
            user_login=user.lower(),
            content=text,
            display_name=str(payload.get("display_name") or user),
            user_id=f"test-{user.lower()}",
            message_id=f"studio-test-{int(time.time() * 1000)}",
            is_broadcaster=role == "broadcaster",
            is_mod=role == "mod",
            is_subscriber=role in ("sub", "broadcaster"),
            timestamp=datetime.now(),
            tags={"simulated": "1"},
        )
        await session.bot.handle_message(message)
        return {"ok": True, "user": user, "text": text}

    def refresh_program_state(self) -> None:
        try:
            program = load_program(self.data_dir)
            self.program_mode = _program_mode(program)
            compiled = self._compile_saved(program)
            self._remember_program(compiled, program)
            self._broadcast("state", state=self.state())
        except Exception:
            log.exception("Could not refresh program state")


def _rule_keys(rules: Any) -> list[str]:
    """Stable identity for every rule, used by dashboard switches and counters.

    Visual-editor rules carry their Blockly block id, which survives edits and
    recompiles.  Code rules have no id, so they are keyed by name plus the
    occurrence index among same-named rules.  That keeps two rules that happen
    to share a name independent instead of toggling together.
    """
    keys: list[str] = []
    seen: dict[str, int] = {}
    for rule in rules:
        metadata = getattr(rule, "metadata", {}) or {}
        block_id = str(metadata.get("block_id", "") or "").strip()
        name = str(getattr(rule, "name", "") or "")
        if block_id:
            keys.append("block:" + block_id)
            continue
        index = seen.get(name, 0)
        seen[name] = index + 1
        keys.append(f"code:{name}#{index}")
    return keys


def _same_workspace(left: Any, right: Any) -> bool:
    """True when two serialized Blockly workspaces describe the same blocks."""
    try:
        return json.dumps(left, sort_keys=True) == json.dumps(right, sort_keys=True)
    except (TypeError, ValueError):
        return False


def _program_mode(program: dict[str, Any]) -> str:
    meta = program.get("meta") if isinstance(program, dict) else None
    mode = meta.get("mode") if isinstance(meta, dict) else ""
    return "dsl" if mode == "dsl" else "blocks"


def _open_path(path: Path) -> None:
    try:
        if sys.platform == "win32":
            os.startfile(str(path))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except Exception:
        log.exception("Could not open %s", path)
