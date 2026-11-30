"""Filesystem helpers for the Studio app (source runs and PyInstaller builds)."""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

log = logging.getLogger(__name__)

APP_NAME = "InteractiveTwitchChat"


def project_root() -> Path:
    """Folder that contains the bundled/static assets."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parents[2]


def resource_path(*parts: str) -> Path:
    return project_root().joinpath(*parts)


def default_data_dir() -> Path:
    override = os.environ.get("ITC_DATA_DIR", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / APP_NAME
    return Path.home() / f".{APP_NAME.lower()}"


def _make_data_dirs(path: Path) -> Path:
    for child in (path, path / "media", path / "logs"):
        child.mkdir(parents=True, exist_ok=True)
    return path


def prepare_data_dir(path: Path) -> Path:
    """Create the data folders, falling back to the per-user folder.

    Packaged builds are often unzipped into ``Program Files`` or another
    read-only location.  Failing to create a folder there must not stop the
    Studio from starting, so use the normal per-user AppData folder instead
    and keep the chosen path in the UI/logs.
    """
    path = Path(path).expanduser().resolve()
    try:
        return _make_data_dirs(path)
    except OSError as exc:
        fallback = default_data_dir().expanduser().resolve()
        if fallback == path:
            raise
        log.warning("Data folder %s is not writable (%s); using %s instead.",
                    path, exc, fallback)
        return _make_data_dirs(fallback)


def studio_assets_dir() -> Path:
    return resource_path("studio_ui")


def overlay_assets_dir() -> Path:
    return resource_path("overlay_assets")


def docs_dir() -> Path:
    return resource_path("docs")
