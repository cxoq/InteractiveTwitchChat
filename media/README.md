# media/

Drop videos, images and sounds here (mp4, webm, gif, png, mp3, ...).

Then from chat or from `rules.py`:

- `!play dance.mp4` — queue it in OBS (or the overlay if OBS is off)
- `!image cat.png` — show it on the overlay
- `play_media("dance.mp4")` — same thing from a rule

Files in this folder are served at `http://127.0.0.1:8765/media/<name>`, so
the overlay can play them and you can preview them in a browser.

Media files are git-ignored; only this README is committed.
