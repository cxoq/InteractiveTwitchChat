"""Media queue: play videos one at a time through OBS or the browser overlay."""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # pragma: no cover
    from .bot import InteractiveBot

log = logging.getLogger(__name__)

VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".ts"}
AUDIO_EXTENSIONS = {".mp3", ".wav", ".ogg", ".flac", ".m4a", ".aac"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg"}
MEDIA_EXTENSIONS = VIDEO_EXTENSIONS | AUDIO_EXTENSIONS | IMAGE_EXTENSIONS


def guess_kind(path: str) -> str:
    suffix = Path(path.split("?")[0]).suffix.lower()
    if suffix in IMAGE_EXTENSIONS:
        return "image"
    if suffix in AUDIO_EXTENSIONS:
        return "audio"
    return "video"


@dataclass
class MediaItem:
    """One thing to show/play.

    ``path`` may be a URL or a file name inside the configured media folder.
    ``source`` is ``auto`` (OBS when possible, overlay otherwise), ``obs`` or
    ``overlay``.
    """

    path: str
    kind: str = "auto"
    source: str = "auto"
    volume: float | None = None
    duration: float = 0.0
    title: str = ""
    position: str = "center"
    extra: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.kind = guess_kind(self.path) if self.kind in ("", "auto") else self.kind

    @classmethod
    def image(cls, path: str, **kwargs: Any) -> "MediaItem":
        return cls(path, kind="image", **kwargs)

    @classmethod
    def video(cls, path: str, **kwargs: Any) -> "MediaItem":
        return cls(path, kind="video", **kwargs)


class MediaQueue:
    """Sequential playback queue shared by OBS and the browser overlay.

    Ordering matters for DougDoug-style bits ("every 10th message plays a
    clip"), so items are processed FIFO instead of all at once.  The overlay
    page has its own queue for visuals, which means overlay items are simply
    forwarded and do not block this queue.
    """

    def __init__(self, bot: "InteractiveBot") -> None:
        self.bot = bot
        self._queue: asyncio.Queue[MediaItem] = asyncio.Queue(
            maxsize=bot.config.media.queue_size
        )
        self._worker: asyncio.Task[None] | None = None
        self._stopping = False
        self.current: MediaItem | None = None
        self.played = 0

    async def start(self) -> None:
        if self._worker is None or self._worker.done():
            self._stopping = False
            self._worker = asyncio.create_task(self._run(), name="media-queue")

    async def stop(self) -> None:
        self._stopping = True
        if self._worker:
            self._worker.cancel()
            await asyncio.gather(self._worker, return_exceptions=True)
            self._worker = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    async def enqueue(self, item: MediaItem | str, **kwargs: Any) -> bool:
        if isinstance(item, str):
            item = MediaItem(item, **kwargs)
        if not self.bot.config.media.enabled:
            log.info("Media disabled; ignoring %s", item.path)
            return False
        try:
            self._queue.put_nowait(item)
        except asyncio.QueueFull:
            log.warning("Media queue is full; dropping %s", item.path)
            return False
        log.info("Queued media: %s (%d waiting)", item.title or item.path,
                 self._queue.qsize())
        self.bot.events.emit("media_queued", item)
        return True

    async def clear(self) -> None:
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
                self._queue.task_done()
            except asyncio.QueueEmpty:
                break
        log.info("Media queue cleared")

    @property
    def size(self) -> int:
        return self._queue.qsize()

    # ------------------------------------------------------------------
    # Worker
    # ------------------------------------------------------------------
    async def _run(self) -> None:
        while not self._stopping:
            item = await self._queue.get()
            try:
                await self._play(item)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("Failed to play %s", item.path)
            finally:
                self._queue.task_done()

    async def _play(self, item: MediaItem) -> None:
        self.current = item
        volume = item.volume
        if volume is None:
            volume = self.bot.config.media.default_volume

        use_obs = item.source == "obs" or (
            item.source == "auto"
            and item.kind in ("video", "audio")
            and self.bot.obs.connected
        )

        self.bot.events.emit("media_started", item)
        started = time.monotonic()

        if use_obs:
            path = self.bot.resolve_media_path(item.path)
            if path is None:
                log.warning("Media file not found: %s", item.path)
                return
            await self.bot.obs.play_media(
                str(path), volume=volume,
                timeout=self.bot.config.media.obs_timeout,
            )
        else:
            url = self.bot.media_url(item.path)
            if not url:
                log.warning("Skipping media %r: not reachable by the overlay.",
                            item.path)
                return
            await self.bot.overlay.show_media(
                url=url,
                kind=item.kind,
                volume=volume,
                duration=item.duration,
                position=item.position,
                title=item.title,
            )
            # The overlay has its own visual queue; don't block on it unless a
            # duration was explicitly requested.
            if item.duration > 0:
                await asyncio.sleep(item.duration)
            else:
                await asyncio.sleep(0.1)

        self.played += 1
        self.bot.events.emit("media_finished", item)
        log.info("Finished media %s in %.1fs", item.title or item.path,
                 time.monotonic() - started)
        self.current = None
