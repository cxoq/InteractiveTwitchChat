"""Safe file storage for the Studio's media library."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from urllib.parse import quote

from ..media import guess_kind

_UNSAFE = re.compile(r"[^A-Za-z0-9._() \-]+")


def safe_name(filename: str) -> str:
    name = Path(filename or "").name.strip().replace("..", ".")
    name = _UNSAFE.sub("_", name).strip(" .")
    return name or "file"


def save_bytes(root: Path, filename: str, data: bytes) -> dict[str, Any]:
    root = root.resolve()
    name = safe_name(filename)
    target = root / name
    if target.exists():
        stem = target.stem
        suffix = target.suffix
        counter = 2
        while target.exists():
            target = root / f"{stem} ({counter}){suffix}"
            counter += 1
    target.write_bytes(data)
    stat = target.stat()
    relative = target.relative_to(root).as_posix()
    return {
        "name": target.name,
        "path": relative,
        "size": stat.st_size,
        "modified": int(stat.st_mtime),
        "kind": guess_kind(relative),
        "url": "/media/" + quote(relative),
    }


def delete_file(root: Path, relative: str) -> bool:
    root = root.resolve()
    try:
        target = (root / relative).resolve()
        target.relative_to(root)
    except (ValueError, OSError):
        return False
    if not target.is_file():
        return False
    try:
        target.unlink()
        return True
    except OSError:
        return False
