"""Read/write the Studio's config.yaml, program.json and ui.json."""

from __future__ import annotations

import json
import logging
from dataclasses import asdict
from pathlib import Path
from typing import Any

import yaml

from ..config import (
    AIConfig,
    BridgeConfig,
    CommandsConfig,
    Config,
    ConfigError,
    EventSubConfig,
    LoggingConfig,
    MediaConfig,
    OBSConfig,
    OverlayConfig,
    SpeechConfig,
    TTSConfig,
    TwitchConfig,
    _build,
)
from .defaults import DEFAULT_CONFIG, DEFAULT_UI, empty_workspace
from .paths import overlay_assets_dir

log = logging.getLogger(__name__)

CONFIG_NAME = "config.yaml"
PROGRAM_NAME = "program.json"
UI_NAME = "ui.json"
CODE_NAME = "code.itc"

_CONFIG_HEADER = """\
# InteractiveTwitchChat — Studio configuration
# Edited from the app's Settings page. The file lives in the app data folder.
# Values set here are stored as-is; keep this file private (it may contain
# OAuth tokens and an OBS password).
"""


def config_path(data_dir: Path) -> Path:
    return data_dir / CONFIG_NAME


def program_path(data_dir: Path) -> Path:
    return data_dir / PROGRAM_NAME


def ui_path(data_dir: Path) -> Path:
    return data_dir / UI_NAME


def code_path(data_dir: Path) -> Path:
    return data_dir / CODE_NAME


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

def ensure_default_config(data_dir: Path) -> Path:
    path = config_path(data_dir)
    if not path.is_file():
        write_config_payload(path, DEFAULT_CONFIG)
    return path


def write_config_payload(path: Path, payload: dict[str, Any]) -> None:
    text = _CONFIG_HEADER + yaml.safe_dump(
        payload, sort_keys=False, allow_unicode=True, default_flow_style=False,
    )
    path.write_text(text, encoding="utf-8")


def load_config(data_dir: Path) -> Config:
    path = ensure_default_config(data_dir)
    config = Config.load(path)
    config.base_dir = data_dir
    config.media_dir = (data_dir / "media").resolve()
    config.assets_dir = overlay_assets_dir()
    config.logging.file = str((data_dir / "logs" / "bot.log").resolve())
    return config


def config_to_dict(config: Config) -> dict[str, Any]:
    """A JSON-friendly, editable dump (local app, secrets intentionally shown)."""
    return {
        "twitch": asdict(config.twitch),
        "obs": asdict(config.obs),
        "overlay": asdict(config.overlay),
        "media": asdict(config.media),
        "commands": asdict(config.commands),
        "tts": asdict(config.tts),
        "logging": asdict(config.logging),
        "bridge": asdict(config.bridge),
        "speech": asdict(config.speech),
        "eventsub": asdict(config.eventsub),
        "ai": asdict(config.ai),
        "dry_run": config.dry_run,
    }


def _merge(current: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
    merged = json.loads(json.dumps(current))
    for key, value in (incoming or {}).items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key].update(value)
        else:
            merged[key] = value
    return merged


def save_config(data_dir: Path, payload: dict[str, Any]) -> Config:
    current = load_config(data_dir)
    merged = _merge(config_to_dict(current), payload or {})

    # Coerce through the same typed builders the CLI uses.
    sections = {
        "twitch": (TwitchConfig, merged.get("twitch")),
        "obs": (OBSConfig, merged.get("obs")),
        "overlay": (OverlayConfig, merged.get("overlay")),
        "media": (MediaConfig, merged.get("media")),
        "commands": (CommandsConfig, merged.get("commands")),
        "tts": (TTSConfig, merged.get("tts")),
        "logging": (LoggingConfig, merged.get("logging")),
        "bridge": (BridgeConfig, merged.get("bridge")),
        "speech": (SpeechConfig, merged.get("speech")),
        "eventsub": (EventSubConfig, merged.get("eventsub")),
        "ai": (AIConfig, merged.get("ai")),
    }
    built: dict[str, Any] = {}
    for name, (cls, value) in sections.items():
        built[name] = _build(cls, value)

    # Write only plain fields (no runtime paths).
    writable = {name: asdict(value) for name, value in built.items()}
    writable["dry_run"] = bool(merged.get("dry_run", False))
    write_config_payload(config_path(data_dir), writable)
    return load_config(data_dir)


# ---------------------------------------------------------------------------
# UI state
# ---------------------------------------------------------------------------

def load_ui(data_dir: Path) -> dict[str, Any]:
    path = ui_path(data_dir)
    data = dict(DEFAULT_UI)
    if path.is_file():
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                data.update({k: saved[k] for k in DEFAULT_UI if k in saved})
        except (OSError, json.JSONDecodeError):
            log.warning("ui.json is unreadable; using defaults")
    if data.get("language") not in ("en", "tr"):
        data["language"] = "en"
    if data.get("theme") not in ("light", "dark"):
        data["theme"] = "dark"
    return data


def save_ui(data_dir: Path, data: dict[str, Any]) -> dict[str, Any]:
    current = load_ui(data_dir)
    for key in DEFAULT_UI:
        if key in (data or {}):
            current[key] = data[key]
    if current.get("language") not in ("en", "tr"):
        current["language"] = "en"
    if current.get("theme") not in ("light", "dark"):
        current["theme"] = "dark"
    ui_path(data_dir).write_text(
        json.dumps(current, indent=2, ensure_ascii=False), encoding="utf-8",
    )
    return current


# ---------------------------------------------------------------------------
# Program
# ---------------------------------------------------------------------------

def load_program(data_dir: Path) -> dict[str, Any]:
    path = program_path(data_dir)
    if not path.is_file():
        return empty_workspace()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        log.warning("program.json is unreadable; starting with an empty program")
        return empty_workspace()
    if not isinstance(data, dict):
        return empty_workspace()
    return data


def save_program(data_dir: Path, data: dict[str, Any]) -> None:
    program_path(data_dir).write_text(
        json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8",
    )


def has_program(data_dir: Path) -> bool:
    return program_path(data_dir).is_file()


# ---------------------------------------------------------------------------
# Simple language source
# ---------------------------------------------------------------------------

def load_code(data_dir: Path) -> str:
    try:
        return code_path(data_dir).read_text(encoding="utf-8")
    except OSError:
        return ""


def save_code(data_dir: Path, source: str) -> None:
    code_path(data_dir).write_text(source or "", encoding="utf-8")


def has_code(data_dir: Path) -> bool:
    return code_path(data_dir).is_file()
