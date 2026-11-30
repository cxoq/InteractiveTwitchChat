"""Typed configuration loaded from YAML with ``${ENV_VAR}`` support."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .utils import expand_env, load_dotenv, resolve_path

DEFAULT_CONFIG_PATH = "config.yaml"


class ConfigError(ValueError):
    """Raised when the configuration is missing required values."""


@dataclass
class TwitchConfig:
    channel: str = ""
    bot_username: str = ""
    oauth_token: str = ""
    client_id: str = ""
    client_secret: str = ""
    bot_user_id: str = ""

    @property
    def token(self) -> str:
        """OAuth token in IRC pass format (``oauth:...``)."""
        token = self.oauth_token.strip()
        if not token:
            return ""
        return token if token.startswith("oauth:") else f"oauth:{token}"

    @property
    def has_helix(self) -> bool:
        """Moderation/API calls require a Client ID (and ideally a secret)."""
        return bool(self.client_id and self.oauth_token)

    def validate(self) -> None:
        missing = []
        if not self.channel:
            missing.append("twitch.channel")
        if not self.bot_username:
            missing.append("twitch.bot_username")
        if not self.oauth_token:
            missing.append("twitch.oauth_token")
        if missing:
            raise ConfigError(
                "Missing required config value(s): " + ", ".join(missing) + ".\n"
                "Copy config.example.yaml to config.yaml and fill them in, or set "
                "the matching environment variables."
            )


@dataclass
class OBSConfig:
    enabled: bool = True
    host: str = "127.0.0.1"
    port: int = 4455
    password: str = ""
    scene: str = "Main"
    media_source: str = "ChatMedia"
    text_source: str = "ChatText"
    auto_create_sources: bool = True
    connect_timeout: float = 3.0

    @property
    def url(self) -> str:
        return f"ws://{self.host}:{self.port}"


@dataclass
class OverlayConfig:
    enabled: bool = True
    host: str = "127.0.0.1"
    port: int = 8765
    assets_dir: str = "overlay_assets"
    media_dir: str = "media"
    open_browser: bool = False
    volume: float = 1.0
    public_url: str = ""
    token: str = ""

    @property
    def base_url(self) -> str:
        if self.public_url:
            return self.public_url.rstrip("/")
        return f"http://{self.host}:{self.port}"

    @property
    def browser_source_url(self) -> str:
        url = f"http://127.0.0.1:{self.port}/"
        if self.token:
            url += f"?token={self.token}"
        return url


@dataclass
class MediaConfig:
    enabled: bool = True
    default_volume: float = 0.8
    obs_timeout: float = 120.0
    queue_size: int = 50

    def __post_init__(self) -> None:
        if self.queue_size < 1:
            self.queue_size = 1


@dataclass
class CommandsConfig:
    enabled: bool = True
    prefix: str = "!"
    admin_users: list[str] = field(default_factory=list)
    allow_mods: bool = True


@dataclass
class TTSConfig:
    enabled: bool = True
    voice: str = ""
    rate: int = 0
    max_chars: int = 500
    # Windows only: "auto" (try SAPI, then OneCore), "sapi" (classic desktop
    # voices) or "onecore" (modern Windows voices, incl. Turkish "Tolga").
    engine: str = "auto"


@dataclass
class LoggingConfig:
    level: str = "INFO"
    file: str = ""
    color: bool = True


@dataclass
class BridgeConfig:
    """Local WebSocket bridge used by browser games and desktop tools."""

    enabled: bool = True
    host: str = "127.0.0.1"
    port: int = 8790
    token: str = ""
    command_timeout: float = 5.0

    @property
    def url(self) -> str:
        return f"ws://{self.host}:{self.port}/ws"


@dataclass
class SpeechConfig:
    """Local speech-to-text (faster-whisper or Windows SAPI)."""

    enabled: bool = False
    model: str = "small"
    device: str = "auto"
    language: str = ""
    source: str = "auto"
    phrase_time_limit: float = 8.0


@dataclass
class EventSubConfig:
    """Twitch EventSub WebSocket (follows, subs, cheers, raids, stream state)."""

    enabled: bool = False
    viewer_poll_seconds: float = 60.0


@dataclass
class AIConfig:
    """Optional AI provider settings.  API keys live in ``ai.json`` / env."""

    enabled: bool = False
    provider: str = "auto"
    model: str = ""
    base_url: str = ""
    timeout: float = 30.0
    max_tokens: int = 400


@dataclass
class Config:
    twitch: TwitchConfig = field(default_factory=TwitchConfig)
    obs: OBSConfig = field(default_factory=OBSConfig)
    overlay: OverlayConfig = field(default_factory=OverlayConfig)
    media: MediaConfig = field(default_factory=MediaConfig)
    commands: CommandsConfig = field(default_factory=CommandsConfig)
    tts: TTSConfig = field(default_factory=TTSConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)
    bridge: BridgeConfig = field(default_factory=BridgeConfig)
    speech: SpeechConfig = field(default_factory=SpeechConfig)
    eventsub: EventSubConfig = field(default_factory=EventSubConfig)
    ai: AIConfig = field(default_factory=AIConfig)
    dry_run: bool = False
    base_dir: Path = field(default_factory=Path.cwd)
    media_dir: Path = field(default_factory=lambda: Path.cwd() / "media")
    assets_dir: Path = field(default_factory=lambda: Path.cwd() / "overlay_assets")

    # ------------------------------------------------------------------
    # Loading
    # ------------------------------------------------------------------
    @classmethod
    def load(cls, path: str | Path = DEFAULT_CONFIG_PATH) -> "Config":
        config_path = Path(path).expanduser()
        if not config_path.is_file():
            raise ConfigError(
                f"Config file not found: {config_path}\n"
                "Copy config.example.yaml to config.yaml first: "
                "`cp config.example.yaml config.yaml`"
            )

        load_dotenv(config_path.parent / ".env")
        raw = expand_env(yaml.safe_load(config_path.read_text(encoding="utf-8")) or {})
        if not isinstance(raw, dict):
            raise ConfigError("config.yaml must contain a YAML mapping at the top level.")

        base = config_path.parent.resolve()
        cfg = cls(
            twitch=_build(TwitchConfig, raw.get("twitch")),
            obs=_build(OBSConfig, raw.get("obs")),
            overlay=_build(OverlayConfig, raw.get("overlay")),
            media=_build(MediaConfig, raw.get("media")),
            commands=_build(CommandsConfig, raw.get("commands")),
            tts=_build(TTSConfig, raw.get("tts")),
            logging=_build(LoggingConfig, raw.get("logging")),
            bridge=_build(BridgeConfig, raw.get("bridge")),
            speech=_build(SpeechConfig, raw.get("speech")),
            eventsub=_build(EventSubConfig, raw.get("eventsub")),
            ai=_build(AIConfig, raw.get("ai")),
            dry_run=_as_bool(raw.get("dry_run", False)),
            base_dir=base,
        )
        cfg.media_dir = resolve_path(base, cfg.overlay.media_dir, "media")
        cfg.assets_dir = resolve_path(base, cfg.overlay.assets_dir, "overlay_assets")
        return cfg

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def ensure_dirs(self) -> None:
        self.media_dir.mkdir(parents=True, exist_ok=True)
        self.assets_dir.mkdir(parents=True, exist_ok=True)

    @property
    def channel(self) -> str:
        return self.twitch.channel.lower().lstrip("#")

    def to_dict(self) -> dict[str, Any]:
        """A JSON-friendly dump with secrets masked (for /api/config)."""
        from dataclasses import asdict

        data = asdict(self)
        for key in ("oauth_token", "client_secret"):
            if data["twitch"].get(key):
                data["twitch"][key] = "***"
        if data["obs"].get("password"):
            data["obs"]["password"] = "***"
        data["base_dir"] = str(data["base_dir"])
        data["media_dir"] = str(data["media_dir"])
        data["assets_dir"] = str(data["assets_dir"])
        return data


def _build(cls: type, data: Any) -> Any:
    """Build a dataclass, ignoring unknown keys and coercing simple types."""
    if not isinstance(data, dict):
        return cls()
    valid = {f.name: f for f in cls.__dataclass_fields__.values()}  # type: ignore[attr-defined]
    kwargs: dict[str, Any] = {}
    for key, value in data.items():
        if key not in valid:
            continue
        annotation = valid[key].type
        try:
            if annotation in (bool, "bool"):
                value = _as_bool(value)
            elif annotation in (int, "int"):
                value = int(value)
            elif annotation in (float, "float"):
                value = float(value)
            elif annotation in (str, "str") and value is None:
                value = ""
        except (TypeError, ValueError):
            raise ConfigError(f"Invalid value for {cls.__name__}.{key}: {value!r}")
        kwargs[key] = value
    return cls(**kwargs)


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"true", "yes", "on", "1"}
    return bool(value)


def detect_config() -> str:
    """Pick config.yaml or fall back to the example with a warning."""
    if Path(DEFAULT_CONFIG_PATH).is_file():
        return DEFAULT_CONFIG_PATH
    if Path("config.example.yaml").is_file():
        return "config.example.yaml"
    return DEFAULT_CONFIG_PATH
