"""Optional text-to-speech using the OS voice (no extra dependencies).

Windows has two separate voice engines:

* ``sapi``    - the classic System.Speech voices ("Microsoft Zira Desktop" …)
* ``onecore`` - the modern Windows voices shown in *Settings > Speech*, which
                include the Turkish "Microsoft Tolga" voice on Turkish systems
                and are often the only ones that speak Turkish.

``engine: auto`` tries SAPI first and falls back to OneCore (for example when
the configured voice only exists in OneCore).  The engine can also be forced
from the Studio settings page.

All speech is queued and spoken by one background worker: ``speak()`` returns
immediately, so a long sentence never pauses chat, rules or the simulation.
The PowerShell helper is started without a console window.
"""

from __future__ import annotations

import asyncio
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import uuid

log = logging.getLogger(__name__)

# Text is passed through the environment, never interpolated into the script,
# so chat text cannot inject PowerShell commands.
_PS_SAPI = (
    "Add-Type -AssemblyName System.Speech; "
    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
    "if ($env:TTS_VOICE) { $s.SelectVoice($env:TTS_VOICE) }; "
    "if ($env:TTS_RATE -match '^-?[0-9]+$') { $s.Rate = [int]$env:TTS_RATE }; "
    "$s.Speak($env:TTS_TEXT)"
)

_PS_ONECORE = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.SpeechSynthesis.SpeechSynthesizer, Windows.Media.SpeechSynthesis, ContentType=WindowsRuntime]
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
  $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
  $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
function Await($op, $type) {
  $task = $asTask.MakeGenericMethod($type).Invoke($null, @($op))
  $task.Wait(-1) | Out-Null
  $task.Result
}
$synth = New-Object Windows.Media.SpeechSynthesis.SpeechSynthesizer
$lang = $synth.Voice.Language
$rate = $env:TTS_RATE
$text = [System.Security.SecurityElement]::Escape($env:TTS_TEXT)
$rateAttr = ''
if ($rate -match '^-?[0-9]+$') {
  $pct = 100 + ([int]$rate * 10)
  if ($pct -lt 30) { $pct = 30 }
  if ($pct -gt 300) { $pct = 300 }
  $rateAttr = " rate='$pct%'"
}
$ssml = "<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='$lang'><prosody$rateAttr>$text</prosody></speak>"
$stream = Await ($synth.SynthesizeSsmlToStreamAsync($ssml)) ([Windows.Media.SpeechSynthesis.SpeechSynthesisStream])
$net = [System.IO.WindowsRuntimeStreamExtensions]::AsStreamForRead($stream)
$fs = [System.IO.File]::Create($env:TTS_OUT)
$net.CopyTo($fs)
$fs.Close(); $net.Close()
$synth.Dispose()
$p = New-Object System.Media.SoundPlayer($env:TTS_OUT)
$p.PlaySync()
Remove-Item $env:TTS_OUT -ErrorAction SilentlyContinue
"""

_ENGINES = ("auto", "sapi", "onecore")


class Speaker:
    """Speak text out loud, optionally with a specific voice.

    Speech is queued: :meth:`speak` only enqueues the text and returns, so the
    caller never waits for the audio to finish.
    """

    # A backlog of 10 sentences is plenty; beyond that chat is too fast to
    # follow the voice anyway and we drop the request instead of lagging.
    _QUEUE_SIZE = 10

    def __init__(self, voice: str = "", rate: int = 0, max_chars: int = 500,
                 engine: str = "auto") -> None:
        self.voice = (voice or "").strip()
        self.rate = rate
        self.max_chars = max_chars
        engine = (engine or "auto").strip().lower()
        self.engine = engine if engine in _ENGINES else "auto"
        self._queue: asyncio.Queue[str] = asyncio.Queue(maxsize=self._QUEUE_SIZE)
        self._worker: asyncio.Task[None] | None = None
        self._disabled = False
        self._reported_failure = False

    @property
    def available(self) -> bool:
        if sys.platform == "win32":
            return shutil.which("powershell") is not None
        if sys.platform == "darwin":
            return shutil.which("say") is not None
        return bool(shutil.which("espeak-ng") or shutil.which("espeak"))

    def _ensure_worker(self) -> None:
        if self._worker is not None and not self._worker.done():
            return
        self._worker = asyncio.create_task(self._drain(), name="itc-tts")

    async def _drain(self) -> None:
        while True:
            text = await self._queue.get()
            try:
                if self._disabled:
                    continue
                await self._run(text)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                if not self._reported_failure:
                    self._reported_failure = True
                    log.warning(
                        "TTS failed (%s). Speech is disabled for this session; "
                        "check the voice name and the tts.engine setting.", exc)
                self._disabled = True
            finally:
                self._queue.task_done()

    async def speak(self, text: str) -> bool:
        """Queue ``text`` for speaking. Returns False when it cannot be spoken."""
        text = (text or "").strip()
        if not text or self._disabled or not self.available:
            return False
        if len(text) > self.max_chars:
            text = text[: self.max_chars].rsplit(" ", 1)[0] + "..."
        try:
            self._queue.put_nowait(text)
        except asyncio.QueueFull:
            log.debug("TTS queue full; dropping: %s", text)
            return False
        self._ensure_worker()
        return True

    async def close(self) -> None:
        """Stop the worker and discard pending speech (used at shutdown)."""
        worker = self._worker
        self._worker = None
        if worker is not None:
            worker.cancel()
            try:
                await worker
            except (asyncio.CancelledError, Exception):
                pass

    async def _run(self, text: str) -> None:
        if sys.platform == "win32":
            await self._run_windows(text)
        elif sys.platform == "darwin":
            cmd = ["say"]
            if self.voice:
                cmd += ["-v", self.voice]
            if self.rate:
                cmd += ["-r", str(int(self.rate) * 60 + 180)]
            cmd.append(text)
            await self._communicate(cmd, text)
        else:
            exe = shutil.which("espeak-ng") or shutil.which("espeak") or "espeak"
            await self._communicate(
                [exe, "-s", str(int(self.rate) * 20 + 160), text], text)

    async def _run_windows(self, text: str) -> None:
        engines = [self.engine] if self.engine != "auto" else ["sapi", "onecore"]
        if self.engine == "onecore":
            engines = ["onecore", "sapi"]
        last_error: Exception | None = None
        for engine in engines:
            try:
                await self._run_windows_engine(engine, text)
                return
            except Exception as exc:  # try the next engine
                last_error = exc
                log.debug("TTS engine %s failed: %s", engine, exc)
        raise RuntimeError(str(last_error) if last_error else "no TTS engine")

    async def _run_windows_engine(self, engine: str, text: str) -> None:
        env = os.environ.copy()
        env["TTS_TEXT"] = text
        env["TTS_RATE"] = str(int(self.rate))
        out_path = ""
        if engine == "onecore":
            out_path = os.path.join(
                tempfile.gettempdir(), f"itc-tts-{uuid.uuid4().hex}.wav")
            env["TTS_OUT"] = out_path
            script = _PS_ONECORE
        else:
            env["TTS_VOICE"] = self.voice
            script = _PS_SAPI
        try:
            await self._communicate(
                ["powershell", "-NoProfile", "-NonInteractive",
                 "-ExecutionPolicy", "Bypass", "-Command", script], text, env)
        finally:
            if out_path:
                try:
                    os.remove(out_path)
                except OSError:
                    pass

    async def _communicate(self, cmd: list[str], text: str,
                           env: dict[str, str] | None = None) -> None:
        kwargs: dict[str, object] = {}
        if sys.platform == "win32":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
            env=env,
            **kwargs,
        )
        # Generous timeout: long messages can take a while to speak.
        try:
            _, stderr = await asyncio.wait_for(
                proc.communicate(), timeout=max(10.0, len(text) / 8)
            )
        except asyncio.TimeoutError:
            proc.kill()
            raise RuntimeError("speech process timed out") from None
        if proc.returncode != 0:
            raise RuntimeError(
                stderr.decode(errors="replace").strip() or "speech failed")
