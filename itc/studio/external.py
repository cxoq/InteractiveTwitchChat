"""Open URLs in the user's browser from the Studio server thread."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import webbrowser

log = logging.getLogger(__name__)


def open_url(url: str) -> bool:
    """Open ``url`` with the default browser.

    ``webbrowser.open`` alone is unreliable inside a frozen windowed app (it
    can silently return without doing anything), so on Windows try the shell
    first and fall back to the other strategies.  Returns ``True`` when one of
    them was accepted.
    """
    if not url:
        return False
    if sys.platform == "win32":
        try:
            os.startfile(url)  # type: ignore[attr-defined]
            log.info("Opened %s with the default browser", url)
            return True
        except Exception:  # noqa: BLE001
            log.debug("os.startfile(%r) failed", url, exc_info=True)
        try:
            subprocess.Popen(
                'start "" "%s"' % url.replace('"', ""),
                shell=True,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            log.info("Opened %s with the Windows shell", url)
            return True
        except Exception:  # noqa: BLE001
            log.debug("cmd start %r failed", url, exc_info=True)
    try:
        return bool(webbrowser.open(url, new=2))
    except Exception:  # noqa: BLE001
        log.debug("webbrowser.open(%r) failed", url, exc_info=True)
        return False
