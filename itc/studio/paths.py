"""Filesystem helpers for the Studio app (source runs and PyInstaller builds)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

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


def prepare_data_dir(path: Path) -> Path:
    path = Path(path).expanduser().resolve()
    for child in (path, path / "media", path / "logs"):
        child.mkdir(parents=True, exist_ok=True)
    return path


def studio_assets_dir() -> Path:
    return resource_path("studio_ui")


def overlay_assets_dir() -> Path:
    return resource_path("overlay_assets")


def docs_dir() -> Path:
    return resource_path("docs")
