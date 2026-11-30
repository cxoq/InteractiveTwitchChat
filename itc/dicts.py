"""Small persistent dictionaries for bot state (the ``dict`` feature).

A dictionary is a named namespace of ``key -> JSON value`` pairs, for example
``budget/<viewer> = 87``.  The Studio exposes them through blocks and the
simple language so rules can give every viewer a word allowance, keep points,
count messages, remember first-time callers and so on.

The store is deliberately tiny and synchronous: rules run one message at a
time on the bot's event loop, so a plain dict is enough.  When a file path is
given every mutation is written through to JSON (atomically) so state survives
restarts of the Studio.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

# Values that behave like numbers are stored as numbers so comparisons and
# arithmetic (``change ... by -1``) work without extra parsing.
_TRUE_WORDS = {"true", "yes", "on"}
_FALSE_WORDS = {"false", "no", "off"}

# A busy channel that stores one entry per viewer would otherwise grow without
# limit (and write an ever-larger JSON file every few seconds).  Per
# dictionary we keep the newest MAX_ENTRIES keys and drop the oldest ones;
# per-viewer counters only need the active chatters anyway.
MAX_ENTRIES = 5000


def coerce_value(raw: Any) -> Any:
    """Turn user input into an int, float, bool or string."""
    if not isinstance(raw, str):
        return raw
    text = raw.strip()
    if not text:
        return ""
    low = text.lower()
    if low in _TRUE_WORDS:
        return True
    if low in _FALSE_WORDS:
        return False
    try:
        if text.lstrip("+-").isdigit():
            return int(text)
    except ValueError:  # pragma: no cover - guarded by isdigit
        pass
    try:
        return float(text.replace(",", "."))
    except ValueError:
        return text


def format_value(value: Any) -> str:
    """Render a stored value inside a chat message."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else f"{value:g}"
    return str(value)


class _DictValues(dict):
    """dict used by ``str.format_map`` with lazy ``{dict.name.key}`` lookup."""

    store: "DictStore | None" = None

    def __missing__(self, key: str) -> str:
        if key.startswith("dict."):
            parts = key.split(".", 2)
            if len(parts) == 3 and self.store is not None:
                return format_value(self.store.get(parts[1], parts[2], ""))
        return "{" + key + "}"


def render_template(template: str, *, message: Any = None,
                    store: "DictStore | None" = None,
                    prefix: str = "!") -> str:
    """Substitute message placeholders in a dictionary key or value.

    ``prefix`` is the configured command prefix (defaults to ``!``); pass the
    bot's prefix so ``{arg1}`` stays correct when the user changes it.
    """
    content = getattr(message, "content", "") if message is not None else ""
    text = str(content or "").strip()
    rest = text
    prefix = prefix or ""
    if prefix and text.startswith(prefix):
        parts = text.split(None, 1)
        rest = parts[1] if len(parts) > 1 else ""
    tokens = rest.split()
    values = _DictValues(
        user=getattr(message, "user_login", "") if message is not None else "",
        name=getattr(message, "display_name", "") if message is not None else "",
        display_name=getattr(message, "display_name", "") if message is not None else "",
        content=content,
        message=content,
        words=len(content.split()) if content else 0,
        chars=len(content) if content else 0,
        args=rest,
        arguments=rest,
        arg_count=len(tokens),
        argcount=len(tokens),
    )
    for index, token in enumerate(tokens[:20], start=1):
        values[f"arg{index}"] = token
    values.store = store
    try:
        return str(template).format_map(values)
    except (ValueError, IndexError):
        return str(template)


class DictStore:
    """Named dictionaries backed by a JSON file (optional)."""

    def __init__(self, path: Path | str | None = None, *,
                 autosave: bool = True) -> None:
        self.path = Path(path) if path is not None else None
        self.data: dict[str, dict[str, Any]] = {}
        self.autosave = autosave
        self.load()
        self.dirty = False

    # -- persistence ----------------------------------------------------
    def load(self) -> None:
        if self.path is None or not self.path.is_file():
            return
        try:
            parsed = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            log.warning("Could not read dictionaries from %s: %s", self.path, exc)
            return
        if not isinstance(parsed, dict):
            return
        for name, entries in parsed.items():
            if isinstance(entries, dict):
                self.data[str(name)] = {
                    str(key): value for key, value in entries.items()
                }

    def _touch(self) -> None:
        """Mark the store dirty and save now when autosave is enabled."""
        self.dirty = True
        if self.autosave:
            self.save()

    def flush(self) -> None:
        """Write pending changes (called on a timer by the Studio)."""
        if self.dirty:
            self.save()

    def save(self) -> None:
        if self.path is None:
            self.dirty = False
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            handle, temp_name = tempfile.mkstemp(
                prefix="dicts-", suffix=".json", dir=str(self.path.parent))
            with os.fdopen(handle, "w", encoding="utf-8") as file:
                json.dump(self.data, file, indent=2, ensure_ascii=False)
            os.replace(temp_name, self.path)
            self.dirty = False
        except OSError as exc:
            log.warning("Could not save dictionaries to %s: %s", self.path, exc)

    # -- reads ----------------------------------------------------------
    def has(self, name: str, key: str) -> bool:
        return key in self.data.get(name, {})

    def get(self, name: str, key: str, default: Any = None) -> Any:
        return self.data.get(name, {}).get(key, default)

    def count(self, name: str) -> int:
        return len(self.data.get(name, {}))

    def names(self) -> list[str]:
        return sorted(self.data)

    def entries(self, name: str, limit: int = 500) -> dict[str, Any]:
        items = self.data.get(name, {})
        return dict(list(items.items())[:max(1, limit)])

    def summary(self) -> dict[str, int]:
        return {name: len(entries) for name, entries in sorted(self.data.items())}

    # -- writes ---------------------------------------------------------
    def _make_room(self, name: str, entries: dict[str, Any]) -> None:
        overflow = len(entries) - MAX_ENTRIES
        if overflow <= 0:
            return
        for old_key in list(entries)[:overflow]:
            del entries[old_key]
        log.warning(
            "Dictionary %r reached %d entries; dropped the %d oldest key(s)",
            name, MAX_ENTRIES, overflow,
        )

    def set(self, name: str, key: str, value: Any) -> Any:
        entries = self.data.setdefault(str(name), {})
        entries[str(key)] = value
        self._make_room(str(name), entries)
        self._touch()
        return value

    def set_default(self, name: str, key: str, value: Any) -> Any:
        """Set ``value`` only when the key is missing; return the value in use."""
        entries = self.data.setdefault(str(name), {})
        key = str(key)
        if key not in entries:
            entries[key] = value
            self._make_room(str(name), entries)
            self._touch()
        return entries[key]

    def increment(self, name: str, key: str, amount: float,
                  default: float = 0.0) -> float:
        entries = self.data.setdefault(str(name), {})
        key = str(key)
        try:
            current = float(entries.get(key, default))
        except (TypeError, ValueError):
            current = float(default)
        total = current + float(amount)
        entries[key] = int(total) if float(total).is_integer() else total
        self._make_room(str(name), entries)
        self._touch()
        return entries[key]

    def delete(self, name: str, key: str) -> bool:
        entries = self.data.get(name)
        if not entries or key not in entries:
            return False
        del entries[key]
        if not entries:
            self.data.pop(name, None)
        self._touch()
        return True

    def clear(self, name: str | None = None) -> int:
        """Remove one dictionary (or all of them); return entries removed."""
        if name is None:
            removed = sum(len(entries) for entries in self.data.values())
            self.data.clear()
        else:
            removed = len(self.data.pop(str(name), {}))
        if removed:
            self._touch()
        return removed
