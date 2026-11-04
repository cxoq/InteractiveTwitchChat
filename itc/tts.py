"""Optional text-to-speech using the OS voice (no extra dependencies).

Windows uses System.Speech through PowerShell, macOS uses ``say`` and Linux
tries ``espeak-ng`` / ``espeak``.  All calls are async and never block the
chat loop; failures downgrade to a log warning.
"""

from __future__ import annotations

import asyncio
import logging
import os
import shutil
import sys

log = logging.getLogger(__name__)

# Text is passed through the environment, never interpolated into the script,
# so chat text cannot inject PowerShell commands.
_PS_SCRIPT = (
    "Add-Type -AssemblyName System.Speech; "
    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
    "if ($env:TTS_VOICE) { $s.SelectVoice($env:TTS_VOICE) }; "
    "if ($env:TTS_RATE -match '^-?[0-9]+$') { $s.Rate = [int]$env:TTS_RATE }; "
    "$s.Speak($env:TTS_TEXT)"
)


class Speaker:
    """Speak text out loud, optionally with a specific voice."""

    def __init__(self, voice: str = "", rate: int = 0, max_chars: int = 500) -> None:
        self.voice = voice
        self.rate = rate
        self.max_chars = max_chars
        self._lock = asyncio.Lock()
        self._disabled = False

    @property
    def available(self) -> bool:
        if sys.platform == "win32":
            return shutil.which("powershell") is not None
        if sys.platform == "darwin":
            return shutil.which("say") is not None
        return bool(shutil.which("espeak-ng") or shutil.which("espeak"))

    async def speak(self, text: str) -> bool:
        text = (text or "").strip()
        if not text or self._disabled or not self.available:
            return False
        if len(text) > self.max_chars:
            text = text[: self.max_chars].rsplit(" ", 1)[0] + "..."

        async with self._lock:
            try:
                await self._run(text)
                return True
            except Exception as exc:
                log.warning("TTS failed (%s); disabling speech for this session.", exc)
                self._disabled = True
                return False

    async def _run(self, text: str) -> None:
        if sys.platform == "win32":
            env = os.environ.copy()
            env["TTS_TEXT"] = text
            env["TTS_VOICE"] = self.voice
            env["TTS_RATE"] = str(int(self.rate))
            proc = await asyncio.create_subprocess_exec(
                "powershell", "-NoProfile", "-NonInteractive", "-Command", _PS_SCRIPT,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
                env=env,
            )
        elif sys.platform == "darwin":
            cmd = ["say"]
            if self.voice:
                cmd += ["-v", self.voice]
            if self.rate:
                cmd += ["-r", str(int(self.rate) * 60 + 180)]
            cmd.append(text)
            proc = await asyncio.create_subprocess_exec(
                *cmd, stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
            )
        else:
            exe = shutil.which("espeak-ng") or shutil.which("espeak") or "espeak"
            proc = await asyncio.create_subprocess_exec(
                exe, "-s", str(int(self.rate) * 20 + 160), text,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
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
            raise RuntimeError(stderr.decode(errors="replace").strip() or "speech failed")
