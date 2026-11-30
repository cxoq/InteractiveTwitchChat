"""First-run defaults for the Studio: config, starter program and UI state."""

from __future__ import annotations

from typing import Any

DEFAULT_CONFIG: dict[str, Any] = {
    "twitch": {
        "channel": "",
        "bot_username": "",
        "oauth_token": "",
        "client_id": "",
        "client_secret": "",
        "bot_user_id": "",
    },
    "obs": {
        "enabled": True,
        "host": "127.0.0.1",
        "port": 4455,
        "password": "",
        "scene": "Main",
        "media_source": "ChatMedia",
        "text_source": "ChatText",
        "auto_create_sources": True,
        "connect_timeout": 3.0,
    },
    "overlay": {
        "enabled": True,
        "host": "127.0.0.1",
        "port": 8765,
        "assets_dir": "overlay_assets",
        "media_dir": "media",
        "open_browser": False,
        "volume": 1.0,
        "public_url": "",
        "token": "",
    },
    "media": {
        "enabled": True,
        "default_volume": 0.8,
        "obs_timeout": 120.0,
        "queue_size": 50,
    },
    "commands": {
        "enabled": True,
        "prefix": "!",
        "admin_users": [],
        "allow_mods": True,
    },
    "tts": {
        "enabled": True,
        "voice": "",
        "rate": 0,
        "max_chars": 500,
        "engine": "auto",
    },
    "logging": {
        "level": "INFO",
        "file": "logs/bot.log",
        "color": True,
    },
    "bridge": {
        "enabled": True,
        "host": "127.0.0.1",
        "port": 8790,
        "token": "",
        "command_timeout": 5.0,
    },
    "speech": {
        "enabled": False,
        "model": "small",
        "device": "auto",
        "language": "",
        "source": "auto",
        "phrase_time_limit": 8.0,
    },
    "eventsub": {
        "enabled": False,
        "viewer_poll_seconds": 60.0,
    },
    "ai": {
        "enabled": False,
        "provider": "auto",
        "model": "",
        "base_url": "",
        "timeout": 30.0,
        "max_tokens": 400,
    },
    "dry_run": False,
}

DEFAULT_UI: dict[str, Any] = {
    "language": "en",
    "theme": "dark",
    "sidebar": True,
    # Dashboard preferences (persist across restarts).
    "rulesEnabled": True,
    "disabledRules": [],
    # Cumulative per-rule fire counts (rule key -> total), kept across sessions.
    "ruleFires": {},
}


def _block(block_type: str, block_id: str, *, x: int = 0, y: int = 0,
           fields: dict[str, Any] | None = None,
           inputs: dict[str, Any] | None = None,
           nxt: dict[str, Any] | None = None) -> dict[str, Any]:
    data: dict[str, Any] = {
        "type": block_type,
        "id": block_id,
        "x": x,
        "y": y,
    }
    if fields:
        data["fields"] = fields
    if inputs:
        data["inputs"] = inputs
    if nxt:
        data["next"] = {"block": nxt}
    return data


def starter_workspace() -> dict[str, Any]:
    """A tiny two-rule program shown the first time the editor opens."""
    greeting_actions = _block(
        "act_reply", "starter-reply", x=0, y=0,
        fields={"TEXT": "Hello {name}! Welcome to the stream."},
    )
    greeting_condition = _block(
        "cond_command", "starter-command", x=0, y=0,
        fields={"COMMAND": "hello", "WHO": "everyone"},
    )
    greeting = _block(
        "itc_rule", "starter-rule-hello", x=48, y=48,
        fields={"NAME": "Welcome new chatters"},
        inputs={
            "CONDITION": {"block": greeting_condition},
            "DO": {"block": greeting_actions},
        },
    )

    counter_actions = _block(
        "act_show_text", "starter-alert", x=0, y=0,
        fields={"TEXT": "Message #{count} from {name}!", "DURATION": "3",
                "POSITION": "top", "STYLE": "caption"},
    )
    counter_condition = _block(
        "cond_nth", "starter-nth", x=0, y=0,
        fields={"N": "100", "MODE": "exactly"},
    )
    counter = _block(
        "itc_rule", "starter-rule-counter", x=48, y=360,
        fields={"NAME": "Every 100th message"},
        inputs={
            "CONDITION": {"block": counter_condition},
            "DO": {"block": counter_actions},
        },
    )

    return {
        "workspace": {
            "blocks": {
                "languageVersion": 0,
                "blocks": [greeting, counter],
            }
        },
        "meta": {"format": "itc-studio", "version": 1},
    }


def empty_workspace() -> dict[str, Any]:
    return {
        "workspace": {"blocks": {"languageVersion": 0, "blocks": []}},
        "meta": {"format": "itc-studio", "version": 1},
    }
