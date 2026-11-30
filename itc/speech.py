"""Local speech-to-text that feeds the same rule pipeline as chat.

Two engines are supported, both optional so the app always starts:

* **faster-whisper** (if installed) transcribes audio files offline and is
  used for ``speech source = whisper``.
* **Windows SAPI** (``System.Speech`` via pythonnet) listens to the default
  microphone for live phrases without any extra download.

Recognised text becomes a normal :class:`itc.events.ChatMessage` with
``source == "speech"``, so ``when I say "hello"`` style conditions and every
other condition work exactly as they do for chat.
"""

from __future__ import annotations

import asyncio
import logging
import sys
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # pragma: no cover
    from .bot import InteractiveBot
    from .config import SpeechConfig

log = logging.getLogger(__name__)

_MAX_PHRASE = 200


def faster_whisper_available() -> bool:
    try:
        import faster_whisper  # noqa: F401
    except Exception:
        return False
    return True


def sapi_available() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import clr  # noqa: F401
    except Exception:
        return False
    return True


def available_engines() -> list[str]:
    engines: list[str] = []
    if faster_whisper_available():
        engines.append("whisper")
    if sapi_available():
        engines.append("sapi")
    return engines


class SpeechRecognizer:
    """Thin wrapper around faster-whisper with lazy imports."""

    def __init__(self, config: "SpeechConfig") -> None:
        self.model_name = (getattr(config, "model", "small") or "small").strip()
        self.device = (getattr(config, "device", "auto") or "auto").strip()
        self.language = (getattr(config, "language", "") or "").strip() or None
        self._model: Any = None

    @property
    def available(self) -> bool:
        return faster_whisper_available()

    def _load(self) -> Any:
        if self._model is not None:
            return self._model
        from faster_whisper import WhisperModel

        device = self.device if self.device not in ("", "auto") else "auto"
        compute = "int8" if device in ("cpu", "auto") else "float16"
        self._model = WhisperModel(self.model_name, device=device,
                                   compute_type=compute)
        return self._model

    def transcribe(self, audio_path: str | Path) -> str:
        """Transcribe a local audio file; returns "" when unavailable."""
        path = Path(audio_path)
        if not self.available or not path.is_file():
            return ""
        model = self._load()
        segments, _info = model.transcribe(
            str(path), language=self.language, vad_filter=True)
        return " ".join(segment.text.strip() for segment in segments).strip()


class SpeechListener:
    """Push recognised phrases into ``bot.feed_event('speech', ...)``."""

    def __init__(self, bot: "InteractiveBot", config: "SpeechConfig") -> None:
        self.bot = bot
        self.config = config
        self.enabled = bool(getattr(config, "enabled", False))
        self.source = (getattr(config, "source", "auto") or "auto").strip()
        self.phrase_time_limit = max(
            1.0, float(getattr(config, "phrase_time_limit", 8.0) or 8.0))
        self.recognizer = SpeechRecognizer(config)
        self.started = False
        self.engine = ""
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    async def start(self) -> bool:
        if not self.enabled or self.started:
            return False
        self._loop = asyncio.get_running_loop()
        if self.source in ("auto", "sapi") and sapi_available():
            self._stop.clear()
            self._thread = threading.Thread(
                target=self._sapi_loop, name="itc-sapi", daemon=True)
            self._thread.start()
            self.started = True
            self.engine = "sapi"
            log.info("Speech: listening with Windows SAPI")
            return True
        engines = available_engines()
        if engines:
            log.info("Speech is idle; use speech.listen_file() or push() "
                     "(available: %s).", ", ".join(engines))
        else:
            log.info("Speech is enabled but no engine is installed. Install "
                     "faster-whisper or run on Windows with pythonnet.")
        return False

    async def stop(self) -> None:
        self._stop.set()
        thread = self._thread
        self._thread = None
        if thread is not None and thread.is_alive():
            await asyncio.to_thread(thread.join, 2.0)
        self.started = False
        self.engine = ""
        self._loop = None

    # ------------------------------------------------------------------
    # Recognised text
    # ------------------------------------------------------------------
    async def push(self, text: str, *, user: str = "you") -> Any:
        """Feed one already-recognised phrase into the rule pipeline."""
        phrase = (text or "").strip()[:_MAX_PHRASE]
        if not phrase:
            return None
        return await self.bot.feed_event("speech", "speech", user=user,
                                         value=phrase)

    def feed(self, text: str, *, user: str = "you") -> None:
        """Thread-safe variant used by the SAPI recognizer thread."""
        phrase = (text or "").strip()[:_MAX_PHRASE]
        if not phrase:
            return
        loop = self._loop
        if loop is None or not loop.is_running():
            return
        try:
            asyncio.run_coroutine_threadsafe(self.push(phrase, user=user), loop)
        except RuntimeError:
            pass

    async def listen_file(self, audio_path: str | Path,
                          *, user: str = "you") -> str:
        """Transcribe a file with faster-whisper and feed the phrase."""
        text = await asyncio.to_thread(self.recognizer.transcribe, audio_path)
        if text:
            await self.push(text, user=user)
        return text

    # ------------------------------------------------------------------
    # Windows SAPI
    # ------------------------------------------------------------------
    def _sapi_loop(self) -> None:
        try:
            import clr

            clr.AddReference("System.Speech")
            from System.Speech.Recognition import (  # type: ignore[import-not-found]
                DictationGrammar,
                SpeechRecognitionEngine,
            )
            from System import TimeSpan  # type: ignore[import-not-found]

            engine = SpeechRecognitionEngine()
            engine.SetInputToDefaultAudioDevice()
            engine.LoadGrammar(DictationGrammar())
            interval = TimeSpan.FromSeconds(self.phrase_time_limit)
        except Exception as exc:
            log.warning("Windows SAPI speech is unavailable: %s", exc)
            self.started = False
            return

        try:
            while not self._stop.is_set():
                try:
                    result = engine.Recognize(interval)
                except Exception as exc:  # pragma: no cover - driver specific
                    log.warning("SAPI recognition failed: %s", exc)
                    self._stop.wait(1.0)
                    continue
                if result is None:
                    continue
                text = str(getattr(result, "Text", "") or "")
                if text.strip():
                    self.feed(text)
        finally:
            try:
                engine.Dispose()
            except Exception:
                pass


__all__ = [
    "SpeechListener",
    "SpeechRecognizer",
    "available_engines",
    "faster_whisper_available",
    "sapi_available",
]
