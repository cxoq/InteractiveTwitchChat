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


# Files the Studio has to overwrite while it runs.  If one of them exists but
# belongs to another Windows account (for example when the app was started
# once as administrator), every save fails with errno 13 even though the
# folder itself accepts new files.
_WRITABLE_FILES = ("config.yaml", "program.json", "ui.json", "code.itc")


def _is_writable_dir(path: Path) -> bool:
    """True when we can create a file *and* overwrite every known data file."""
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".itc-write-probe"
        probe.write_text("probe", encoding="utf-8")
        probe.unlink()
    except OSError:
        return False
    for name in _WRITABLE_FILES:
        target = path / name
        if not target.exists():
            continue
        try:
            with open(target, "a", encoding="utf-8"):
                pass
        except OSError:
            return False
    return True


def _fallback_candidates(requested: Path) -> list[Path]:
    seen: set[str] = set()
    candidates: list[Path] = []

    def add(candidate: Path | None) -> None:
        if candidate is None:
            return
        try:
            resolved = candidate.expanduser().resolve()
        except OSError:
            return
        key = str(resolved).lower()
        if key in seen:
            return
        seen.add(key)
        candidates.append(resolved)

    add(requested)
    add(default_data_dir())
    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA")
        if local:
            add(Path(local) / APP_NAME)
    add(Path.home() / f".{APP_NAME.lower()}")
    import tempfile

    add(Path(tempfile.gettempdir()) / APP_NAME)
    return candidates


def _copy_existing(requested: Path, target: Path) -> None:
    """Carry readable settings into the new folder so nothing is lost."""
    for name in _WRITABLE_FILES:
        source = requested / name
        destination = target / name
        if not source.is_file() or destination.exists():
            continue
        try:
            destination.write_bytes(source.read_bytes())
        except OSError:
            log.debug("Could not copy %s to %s", source, destination,
                      exc_info=True)


def prepare_data_dir(path: Path) -> Path:
    """Create the data folders, falling back to a folder we can write to.

    Packaged builds are often unzipped into ``Program Files`` or another
    read-only location, and an old data folder can keep files owned by a
    different Windows account.  In both cases saving would fail with errno 13
    (permission denied), so probe real writes here and pick the first folder
    that passes.  Existing settings are copied to the fallback.
    """
    requested = Path(path).expanduser().resolve()
    for candidate in _fallback_candidates(requested):
        try:
            _make_data_dirs(candidate)
        except OSError as exc:
            log.warning("Data folder %s cannot be created (%s).", candidate, exc)
            continue
        if _is_writable_dir(candidate):
            if candidate != requested:
                log.warning(
                    "Data folder %s is not writable; using %s instead.",
                    requested, candidate,
                )
                _copy_existing(requested, candidate)
            return candidate
        log.warning("Data folder %s is not writable; trying another folder.",
                    candidate)
    raise OSError(
        "No writable app data folder was found. Tried: "
        + ", ".join(str(item) for item in _fallback_candidates(requested))
    )


def studio_assets_dir() -> Path:
    return resource_path("studio_ui")


def overlay_assets_dir() -> Path:
    return resource_path("overlay_assets")


def docs_dir() -> Path:
    return resource_path("docs")
