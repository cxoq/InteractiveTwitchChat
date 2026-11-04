"""OBS Studio control through obs-websocket v5 (``obsws-python``).

OBS is optional.  If it is disabled, not running, or the library is missing,
every method becomes a safe no-op that logs once, so the chat program still
works with just the browser overlay.

Requires OBS 28+ with Tools -> WebSocket Server Settings enabled.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

from .config import OBSConfig

log = logging.getLogger(__name__)


class OBSController:
    """Async wrapper around ``obsws_python`` with media-end events."""

    def __init__(self, config: OBSConfig) -> None:
        self.config = config
        self.connected = False
        self._req: Any = None
        self._events: Any = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._media_done: dict[str, asyncio.Event] = {}
        self._warned_missing = False
        self._lock = asyncio.Lock()

    # ------------------------------------------------------------------
    # Connection
    # ------------------------------------------------------------------
    async def connect(self) -> bool:
        if not self.config.enabled:
            log.info("OBS integration disabled in config.")
            return False
        try:
            import obsws_python as obs  # type: ignore
        except ImportError:
            if not self._warned_missing:
                log.warning(
                    "obsws-python is not installed; OBS features are disabled. "
                    "Install it with: pip install obsws-python"
                )
                self._warned_missing = True
            return False

        self._loop = asyncio.get_running_loop()

        def _open() -> tuple[Any, Any]:
            req = obs.ReqClient(
                host=self.config.host, port=self.config.port,
                password=self.config.password, timeout=self.config.connect_timeout,
            )
            events = None
            try:
                events = obs.EventClient(
                    host=self.config.host, port=self.config.port,
                    password=self.config.password, timeout=self.config.connect_timeout,
                )
                events.callbacks.on_media_input_playback_ended = \
                    self._on_media_ended
                events.callbacks.on_exit_started = self._on_obs_exit
            except Exception:
                log.debug("OBS event client unavailable; media timing falls back "
                          "to a timeout.", exc_info=True)
            return req, events

        try:
            self._req, self._events = await asyncio.to_thread(_open)
        except Exception as exc:
            log.warning(
                "Could not connect to OBS at %s (%s). Is OBS running and the "
                "WebSocket server enabled? Chat features still work.",
                self.config.url, exc,
            )
            self.connected = False
            return False

        self.connected = True
        log.info("Connected to OBS at %s", self.config.url)
        await self._ensure_sources()
        return True

    async def disconnect(self) -> None:
        req, events = self._req, self._events
        self._req = self._events = None
        self.connected = False
        for client in (events, req):
            if client is None:
                continue
            try:
                await asyncio.to_thread(client.disconnect)
            except Exception:
                pass

    async def _call(self, fn_name: str, *args: Any, **kwargs: Any) -> Any:
        """Run a blocking obsws call in a thread; no-op when disconnected."""
        if not self.connected or self._req is None:
            return None
        fn = getattr(self._req, fn_name, None)
        if fn is None:
            log.warning("OBS request %s is not available.", fn_name)
            return None
        try:
            return await asyncio.to_thread(fn, *args, **kwargs)
        except Exception as exc:
            log.warning("OBS request %s failed: %s", fn_name, exc)
            return None

    async def request(self, name: str, **fields: Any) -> Any:
        """Raw obs-websocket request, e.g. ``request("TriggerHotkeyByName", ...)``."""
        return await self._call("call_request", name, fields or None)

    # ------------------------------------------------------------------
    # Sources / scenes
    # ------------------------------------------------------------------
    async def _ensure_sources(self) -> None:
        if not self.config.auto_create_sources or not self.connected:
            return
        scene = self.config.scene
        media = self.config.media_source
        existing = await self._call("get_input_settings", media)
        if existing is None:
            result = await self._call(
                "create_input", scene, media, "ffmpeg_source",
                {
                    "local_file": "",
                    "looping": False,
                    "restart_on_activate": False,
                    "close_when_inactive": False,
                },
                True,
            )
            if result is not None:
                log.info("Created OBS media source %r in scene %r", media, scene)
                await self._call("set_input_volume", media, volume_mul=1.0)

    async def set_scene(self, scene_name: str) -> bool:
        result = await self._call("set_current_program_scene", scene_name)
        if result is not None:
            log.info("OBS scene -> %s", scene_name)
            return True
        return False

    async def current_scene(self) -> str:
        result = await self._call("get_current_program_scene")
        return getattr(result, "current_program_scene_name", "") if result else ""

    async def set_source_visible(self, source_name: str, visible: bool,
                                 scene: str | None = None) -> bool:
        scene = scene or await self.current_scene()
        if not scene:
            return False
        item = await self._call("get_scene_item_id", scene, source_name)
        item_id = getattr(item, "scene_item_id", None)
        if item_id is None:
            log.warning("OBS source %r not found in scene %r", source_name, scene)
            return False
        result = await self._call("set_scene_item_enabled", scene, item_id, visible)
        if result is not None:
            log.info("OBS source %r -> %s", source_name, "visible" if visible else "hidden")
            return True
        return False

    async def show_source(self, source_name: str, scene: str | None = None) -> bool:
        return await self.set_source_visible(source_name, True, scene)

    async def hide_source(self, source_name: str, scene: str | None = None) -> bool:
        return await self.set_source_visible(source_name, False, scene)

    async def set_text(self, text: str, source: str | None = None,
                       scene: str | None = None) -> bool:
        source = source or self.config.text_source
        result = await self._call(
            "set_input_settings", source, {"text": text}, overlay=True
        )
        if result is None:
            log.warning("OBS text source %r not found (create it or change "
                        "obs.text_source).", source)
            return False
        return True

    # ------------------------------------------------------------------
    # Media
    # ------------------------------------------------------------------
    async def play_media(self, file_path: str, *, volume: float = 1.0,
                         timeout: float = 120.0) -> bool:
        """Load and play a file in the configured media source, then wait."""
        if not self.connected:
            log.warning("OBS not connected; cannot play %s", file_path)
            return False
        path = str(Path(file_path).resolve())
        source = self.config.media_source

        result = await self._call(
            "set_input_settings", source,
            {
                "local_file": path,
                "looping": False,
                "restart_on_activate": False,
                "close_when_inactive": False,
            },
            overlay=True,
        )
        if result is None:
            log.warning("OBS media source %r is missing; create it in OBS or set "
                        "obs.auto_create_sources.", source)
            return False

        await self._call("set_input_volume", source,
                         volume_mul=max(0.0, min(1.0, volume)))

        done = self._media_event(source)
        done.clear()
        await self._call("call_request", "SetMediaInputAction",
                         {"inputName": source,
                          "mediaAction": "OBS_WEBSOCKET_MEDIA_INPUT_ACTION_RESTART"})
        log.info("OBS playing %s", path)

        try:
            await asyncio.wait_for(done.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            log.warning("OBS media %s did not report completion within %.0fs; "
                        "continuing.", Path(path).name, timeout)
            return False
        return True

    async def stop_media(self) -> None:
        await self._call("call_request", "SetMediaInputAction",
                         {"inputName": self.config.media_source,
                          "mediaAction": "OBS_WEBSOCKET_MEDIA_INPUT_ACTION_STOP"})

    def _media_event(self, source: str) -> asyncio.Event:
        event = self._media_done.get(source)
        if event is None:
            event = asyncio.Event()
            self._media_done[source] = event
        return event

    # Called from obsws-python's event thread ---------------------------
    def _on_media_ended(self, data: Any) -> None:
        name = getattr(data, "input_name", None)
        if name is None and isinstance(data, dict):
            name = data.get("inputName") or data.get("input_name")
        self._set_media_event(name)

    def _on_obs_exit(self, data: Any = None) -> None:
        self.connected = False
        log.warning("OBS is shutting down; OBS features disabled until restart.")

    def _set_media_event(self, source: str | None) -> None:
        if not source or not self._loop:
            return
        event = self._media_done.get(source)
        if event is not None:
            self._loop.call_soon_threadsafe(event.set)
