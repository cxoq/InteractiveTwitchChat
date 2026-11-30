"""Per-viewer profiles stored in a small SQLite database.

The dictionary store is perfect for simple counters, but some streams need a
place where every viewer has several fields (points, deaths, first seen,
custom stats) and where the bot can ask "who is on top?".  This module keeps
that data in one SQLite file under the Studio data directory.

The API is intentionally tiny and safe to call from the bot's event loop::

    profiles = ProfileStore(path)
    profiles.add("alice", "points", 5, display_name="Alice")
    profiles.get("alice")            # {...}
    profiles.top("points", 10)       # [("alice", 5), ...]
    profiles.reset("alice")          # forget one viewer
"""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Iterable, Mapping

log = logging.getLogger(__name__)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS profiles (
    login        TEXT PRIMARY KEY,
    display_name TEXT NOT NULL DEFAULT '',
    data         TEXT NOT NULL DEFAULT '{}',
    messages     INTEGER NOT NULL DEFAULT 0,
    first_seen   REAL NOT NULL DEFAULT 0,
    last_seen    REAL NOT NULL DEFAULT 0
);
"""


def _login(value: Any) -> str:
    return str(value or "").strip().lower().lstrip("@")


class ProfileStore:
    """Viewer profiles backed by SQLite (``:memory:`` for temporary stores)."""

    def __init__(self, path: Path | str | None = None) -> None:
        self.path = str(path) if path is not None else ":memory:"
        self.persistent = self.path != ":memory:"
        self.error: str = ""
        self._lock = threading.Lock()
        self._db = self._open(self.path)
        self._db.row_factory = sqlite3.Row
        try:
            with self._lock, self._db:
                self._db.executescript(_SCHEMA)
        except sqlite3.DatabaseError as exc:
            log.warning("Profiles database is damaged (%s); using memory for "
                        "this session.", exc)
            self._db.close()
            self.path = ":memory:"
            self.persistent = False
            self.error = str(exc)
            self._db = sqlite3.connect(":memory:", check_same_thread=False)
            self._db.row_factory = sqlite3.Row
            with self._lock, self._db:
                self._db.executescript(_SCHEMA)

    def _open(self, path: str) -> sqlite3.Connection:
        """Open the database, falling back to memory if the file is unusable.

        A packaged build can run from a read-only folder, a locked backup disk
        or a profile written by a newer SQLite.  Profiles are a convenience,
        not a core feature, so a broken file must never stop the bot from
        starting: log a warning and keep the data in memory for this session.
        """
        if path != ":memory:":
            try:
                Path(path).parent.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                log.warning("Profiles folder is not writable (%s); using memory.",
                            exc)
                self.path = ":memory:"
                self.persistent = False
                self.error = str(exc)
                return sqlite3.connect(":memory:", check_same_thread=False)
        try:
            return sqlite3.connect(path, check_same_thread=False)
        except sqlite3.Error as exc:
            log.warning("Could not open profiles database %s (%s); using "
                        "memory for this session.", path, exc)
            self.path = ":memory:"
            self.persistent = False
            self.error = str(exc)
            return sqlite3.connect(":memory:", check_same_thread=False)

    # -- lifecycle ------------------------------------------------------
    def close(self) -> None:
        with self._lock:
            self._db.close()

    # -- helpers --------------------------------------------------------
    @staticmethod
    def _row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        try:
            fields = json.loads(row["data"] or "{}")
        except json.JSONDecodeError:  # pragma: no cover - defensive
            fields = {}
        return {
            "login": row["login"],
            "display_name": row["display_name"],
            "messages": row["messages"],
            "first_seen": row["first_seen"],
            "last_seen": row["last_seen"],
            "fields": fields if isinstance(fields, dict) else {},
        }

    def _ensure(self, login: str, display_name: str = "") -> None:
        now = time.time()
        self._db.execute(
            "INSERT INTO profiles (login, display_name, data, messages, "
            "first_seen, last_seen) VALUES (?, ?, '{}', 0, ?, ?) "
            "ON CONFLICT(login) DO NOTHING",
            (login, display_name, now, now),
        )
        if display_name:
            self._db.execute(
                "UPDATE profiles SET display_name = ?, last_seen = ? "
                "WHERE login = ?",
                (display_name, now, login),
            )

    def _read(self, login: str) -> dict[str, Any] | None:
        row = self._db.execute(
            "SELECT * FROM profiles WHERE login = ?", (login,)).fetchone()
        return self._row_to_dict(row)

    # -- reads ----------------------------------------------------------
    def get(self, login: str) -> dict[str, Any] | None:
        login = _login(login)
        if not login:
            return None
        with self._lock:
            return self._read(login)

    def get_field(self, login: str, key: str, default: Any = None) -> Any:
        profile = self.get(login)
        if profile is None:
            return default
        return profile["fields"].get(str(key), default)

    def count(self) -> int:
        with self._lock:
            row = self._db.execute("SELECT COUNT(*) AS n FROM profiles").fetchone()
        return int(row["n"] if row else 0)

    def top(self, key: str, limit: int = 10) -> list[tuple[str, float]]:
        """Return ``[(login, value), ...]`` ordered high to low."""
        key = str(key)
        rows: list[tuple[str, float]] = []
        with self._lock:
            for row in self._db.execute("SELECT login, data FROM profiles"):
                try:
                    fields = json.loads(row["data"] or "{}")
                    value = float(fields.get(key))
                except (TypeError, ValueError, json.JSONDecodeError):
                    continue
                rows.append((row["login"], value))
        rows.sort(key=lambda pair: pair[1], reverse=True)
        return rows[:max(1, int(limit))]

    # -- writes ---------------------------------------------------------
    def set(self, login: str, *, display_name: str = "",
            **fields: Any) -> dict[str, Any]:
        """Merge ``fields`` into a profile (replacing existing values)."""
        login = _login(login)
        if not login:
            raise ValueError("profile login cannot be empty")
        with self._lock, self._db:
            self._ensure(login, display_name)
            profile = self._read(login) or {"fields": {}}
            data = dict(profile["fields"])
            data.update({str(key): value for key, value in fields.items()})
            self._db.execute(
                "UPDATE profiles SET data = ?, last_seen = ? WHERE login = ?",
                (json.dumps(data, ensure_ascii=False), time.time(), login),
            )
            return self._read(login) or {}

    def add(self, login: str, key: str, amount: float = 1, *,
            default: float = 0, display_name: str = "") -> float:
        """Add ``amount`` to a numeric field and return the new value."""
        login = _login(login)
        if not login:
            raise ValueError("profile login cannot be empty")
        key = str(key)
        with self._lock, self._db:
            self._ensure(login, display_name)
            profile = self._read(login) or {"fields": {}}
            data = dict(profile["fields"])
            try:
                current = float(data.get(key, default))
            except (TypeError, ValueError):
                current = float(default)
            total = current + float(amount)
            data[key] = int(total) if float(total).is_integer() else total
            self._db.execute(
                "UPDATE profiles SET data = ?, last_seen = ? WHERE login = ?",
                (json.dumps(data, ensure_ascii=False), time.time(), login),
            )
        return data[key]

    def record_message(self, login: str, display_name: str = "") -> int:
        """Count one chat message for a viewer and return the total."""
        login = _login(login)
        if not login:
            return 0
        now = time.time()
        with self._lock, self._db:
            self._ensure(login, display_name)
            self._db.execute(
                "UPDATE profiles SET messages = messages + 1, last_seen = ? "
                "WHERE login = ?",
                (now, login),
            )
            row = self._db.execute(
                "SELECT messages FROM profiles WHERE login = ?",
                (login,)).fetchone()
        return int(row["messages"] if row else 0)

    def reset(self, login: str | None = None, key: str | None = None) -> int:
        """Remove profiles, one field, or everything.

        * ``reset("alice")`` deletes Alice's profile.
        * ``reset("alice", "points")`` deletes only that field.
        * ``reset(key="points")`` deletes the field for every viewer.
        * ``reset()`` empties the store.
        """
        login = _login(login) if login is not None else None
        key = str(key) if key is not None else None
        with self._lock, self._db:
            if key is None:
                if login:
                    cursor = self._db.execute(
                        "DELETE FROM profiles WHERE login = ?", (login,))
                else:
                    cursor = self._db.execute("DELETE FROM profiles")
                return cursor.rowcount if cursor.rowcount > 0 else 0

            rows = self._db.execute(
                "SELECT login, data FROM profiles"
                + (" WHERE login = ?" if login else ""),
                ((login,) if login else ()),
            ).fetchall()
            changed = 0
            for row in rows:
                try:
                    fields = json.loads(row["data"] or "{}")
                except json.JSONDecodeError:
                    continue
                if key in fields:
                    del fields[key]
                    self._db.execute(
                        "UPDATE profiles SET data = ? WHERE login = ?",
                        (json.dumps(fields, ensure_ascii=False), row["login"]),
                    )
                    changed += 1
            return changed

    # -- migration ------------------------------------------------------
    def migrate_from_dicts(self, mapping: Mapping[str, Mapping[str, Any]]) -> int:
        """Copy ``{login: {field: value}}`` data into the store.

        Existing profiles are merged, not replaced.  Returns the number of
        profiles touched.
        """
        touched = 0
        for raw_login, fields in mapping.items():
            login = _login(raw_login)
            if not login or not isinstance(fields, Mapping):
                continue
            self.set(login, **dict(fields))
            touched += 1
        return touched

    def migrate_from_store(self, store: Any, name: str, *,
                           field: str = "") -> int:
        """Migrate one dictionary namespace (``DictStore``-like) to profiles.

        Scalar entries are stored under ``field`` (default: ``name``).
        """
        entries: Iterable[tuple[str, Any]] = (
            store.data.get(name, {}) if hasattr(store, "data") else {}).items()
        mapping: dict[str, Mapping[str, Any]] = {}
        for login, value in entries:
            if isinstance(value, Mapping):
                mapping[str(login)] = value
            else:
                mapping[str(login)] = {field or name: value}
        return self.migrate_from_dicts(mapping)


__all__ = ["ProfileStore"]
