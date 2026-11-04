"""Small shared helpers: IRC parsing, environment expansion and paths."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Environment / config helpers
# ---------------------------------------------------------------------------

_ENV_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")


def expand_env(value: Any) -> Any:
    """Recursively replace ``${VAR}`` / ``${VAR:-default}`` in config values.

    Unknown variables without a default expand to an empty string, which keeps
    optional settings (like an OBS password) optional.
    """
    if isinstance(value, str):
        def _sub(match: re.Match[str]) -> str:
            name, default = match.group(1), match.group(2)
            return os.environ.get(name, default if default is not None else "")

        return _ENV_PATTERN.sub(_sub, value)
    if isinstance(value, list):
        return [expand_env(v) for v in value]
    if isinstance(value, dict):
        return {k: expand_env(v) for k, v in value.items()}
    return value


def load_dotenv(path: str | Path) -> None:
    """Minimal ``.env`` loader (no third-party dependency).

    Existing environment variables win, so a real shell variable is never
    silently overridden by a file.
    """
    path = Path(path)
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key, val = key.strip(), val.strip()
        if val[:1] in {'"', "'"} and val[-1:] == val[:1]:
            val = val[1:-1]
        os.environ.setdefault(key, val)


def resolve_path(base: Path, value: str | None, default: str | None = None) -> Path:
    """Resolve a possibly-relative path against ``base`` (the config folder)."""
    raw = value or default or ""
    p = Path(raw).expanduser()
    if not p.is_absolute():
        p = base / p
    return p.resolve()


# ---------------------------------------------------------------------------
# IRC parsing (Twitch chat)
# ---------------------------------------------------------------------------

_IRC_ESCAPES = {
    r"\s": " ",
    r"\:": ";",
    r"\\": "\\",
    r"\r": "\r",
    r"\n": "\n",
}


def unescape_tag(value: str) -> str:
    out = []
    i = 0
    while i < len(value):
        if value[i] == "\\" and i + 1 < len(value):
            out.append(_IRC_ESCAPES.get(value[i:i + 2], value[i + 1]))
            i += 2
        else:
            out.append(value[i])
            i += 1
    return "".join(out)


def parse_tags(raw: str) -> dict[str, str]:
    """Parse the ``@key=value;key2=value2`` prefix of an IRC line."""
    tags: dict[str, str] = {}
    for chunk in raw.split(";"):
        if not chunk:
            continue
        key, sep, value = chunk.partition("=")
        tags[key] = unescape_tag(value) if sep else ""
    return tags


def parse_irc_line(line: str) -> dict[str, Any]:
    """Parse a single IRC line into ``{tags, prefix, command, params, raw}``."""
    line = line.rstrip("\r\n")
    tags: dict[str, str] = {}
    prefix = ""

    if line.startswith("@"):
        tag_part, _, line = line.partition(" ")
        tags = parse_tags(tag_part[1:])
    if line.startswith(":"):
        prefix, _, line = line.partition(" ")
        prefix = prefix[1:]

    command, _, rest = line.partition(" ")

    # The final IRC parameter may contain spaces and is prefixed by " :".
    # For commands with a single trailing parameter (``PING :tmi.twitch.tv``)
    # the space is consumed above, so rest starts directly with the colon.
    if rest.startswith(":"):
        params = [rest[1:]]
    elif " :" in rest:
        middle, trailing = rest.split(" :", 1)
        params = middle.split() if middle else []
        params.append(trailing)
    else:
        params = rest.split() if rest else []

    return {
        "tags": tags,
        "prefix": prefix,
        "command": command.upper(),
        "params": params,
        "raw": line,
    }


def irc_nick_prefix(prefix: str) -> str:
    """``nick!nick@nick.tmi.twitch.tv`` -> ``nick``."""
    return prefix.split("!", 1)[0]


def parse_emotes(raw: str) -> list[dict[str, Any]]:
    """Parse the ``emotes`` tag into ``[{id, ranges: [(start, end)]}]``."""
    emotes = []
    for chunk in filter(None, raw.split("/")):
        emote_id, _, positions = chunk.partition(":")
        ranges = []
        for pos in filter(None, positions.split(",")):
            start, _, end = pos.partition("-")
            try:
                ranges.append((int(start), int(end)))
            except ValueError:
                continue
        emotes.append({"id": emote_id, "ranges": ranges})
    return emotes


def human_duration(seconds: float) -> str:
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60}m {seconds % 60}s"
    return f"{seconds // 3600}h {(seconds % 3600) // 60}m"
