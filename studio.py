#!/usr/bin/env python3
"""Start the visual InteractiveTwitchChat Studio.

    python studio.py                 # native window (or browser fallback)
    python studio.py --browser       # open in your browser
    python studio.py --no-browser    # only start the local server
    python studio.py --port 9000 --data-dir ./data
"""

from __future__ import annotations

from itc.studio.app import main

if __name__ == "__main__":
    raise SystemExit(main())
