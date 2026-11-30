# InteractiveTwitchChat

**Let Twitch chat run your stream.** InteractiveTwitchChat watches your chat in
real time and runs the rules you build in its local Studio — no programming
required. Connect blocks (or write a few English-like lines), press **Save**,
and go live.

- Play a video when chat types `dance`
- Ban the author of the 1000th message
- Run giveaways and polls without leaving chat
- Show alerts, images and media in OBS or a browser overlay
- Test everything with simulated chat before connecting Twitch

Everything runs on your machine. No account, cloud service or telemetry.

---

## Quick start

### Windows (ready-to-run)

1. Download or build `InteractiveTwitchChat\` (the whole folder).
2. Run `InteractiveTwitchChat.exe`.
3. Open **Settings**, enter your channel and bot token, then **Save**.
4. Open **Dashboard**, press **Test** to try simulated chat, then **Start**.

Ship the whole folder, not a lone `.exe`. The folder build needs no temporary
unpacking and starts faster on locked-down machines.

### From source

```bash
git clone https://github.com/cxoq/InteractiveTwitchChat.git InteractiveTwitchChat
cd InteractiveTwitchChat

python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
python studio.py            # native window (browser fallback)
python studio.py --browser  # open in your default browser
```

Python 3.10+ is required. OBS Studio 28+ is optional.

---

## The Studio

The Studio is a local control panel with two interchangeable editors that share
one project:

**Editor (blocks)** — drag Scratch-style blocks for triggers, actions,
moderation, overlay effects, OBS scenes, media, games and variables.

**Code (Simple language)** — a short, indentation-based language for the same
rules. Command names are written **without** the chat prefix; the prefix from
Settings is added automatically.

```text
when command "dance"
    play media "dance.mp4"
    show alert "Dance time!" for 3 seconds titled "HYPE"

when command "giveaway" for admins
    start giveaway for {arg1} seconds keyword "join" with {arg2} winners
    announce "Giveaway started! Type join to enter." as green
```

The admin runs `giveaway 120 2` in chat: 120 seconds, two winners. Without
arguments the giveaway falls back to 120 seconds and one winner. Every example
in the Studio uses chat arguments where it makes sense, so one rule can be
reused instead of hard-coding values.

Switching editors is safe: the active program is kept, and an old block copy
can never silently replace your code.

---

## Features

| Area | What you get |
|---|---|
| **Rules** | Keyword, regex, nth message, random, burst, cooldown and user/role conditions with AND/OR/NOT |
| **Moderation** | Ban, timeout, unban, delete messages, announcements and shoutouts through Twitch Helix |
| **OBS** | Switch scenes, show/hide sources, update text, play media through a managed media source |
| **Overlay** | Transparent browser source for alerts, text, images, video and sound; works with or without OBS |
| **Media** | FIFO clip queue; plays in OBS when available, otherwise on the overlay |
| **Games** | Keyword giveaways with a live timer and polls with numeric or named votes |
| **TTS** | Speaks chat with the operating system voice |
| **Simulation** | Fake chat, dry-run moderation, instant start/stop — no credentials needed |
| **Interface** | English and Turkish, dark and light themes, live logs, searchable help and offline guide |

---

## Configuration and data

The Studio writes everything to one app-data folder
(`%APPDATA%\InteractiveTwitchChat\` on Windows):

```text
config.yaml   Twitch, OBS and overlay settings (private)
program.json  your blocks and the active editor mode
code.itc      your Simple-language program
ui.json       language, theme and window state
media\        videos, images and sounds
logs\         app logs
```

Use `--data-dir PATH` (or `ITC_DATA_DIR=...`) to store it elsewhere.

For OBS, add a **Browser Source** pointing at the overlay URL shown in the
Studio (default `http://127.0.0.1:8765`). The overlay also opens in a normal
browser for testing.

---

## Built-in chat commands

The prefix is `!` by default and can be changed in Settings. Commands marked
**admin** are limited to the broadcaster, configured admin users and mods.

| Command | Who | What |
|---|---|---|
| `commands`, `help` | all | List commands |
| `ping`, `count` | all | Liveness / message and uptime stats |
| `vote <option>` | all | Vote in the active poll |
| `status` | admin | Chat, OBS and overlay status |
| `raffle [secs] [keyword] [winners]` | admin | Start a giveaway |
| `draw`, `cancelraffle` | admin | Draw or cancel a giveaway |
| `poll [secs] question \| a \| b` | admin | Start a poll |
| `endpoll` | admin | Finish the poll and show results |
| `play`, `image`, `text`, `alert`, `tts` | admin | Media, overlay and speech |
| `scene`, `source` | admin | OBS control |
| `ban`, `timeout`, `unban` | admin | Moderation |
| `announce`, `so` | admin | Announcement / shoutout |
| `rules`, `enable`, `disable` | admin | Inspect or toggle rules |
| `say`, `reload`, `overlay` | admin | Misc |

---

## Build and test

```bat
build_exe.bat
:: dist\InteractiveTwitchChat\InteractiveTwitchChat.exe
:: dist\InteractiveTwitchChat.zip
```

```bash
python -m unittest discover -s tests -v
```

The test suite runs without Twitch or OBS credentials.

---

## Safety

- `config.yaml` and `.env` contain secrets and are git-ignored. Never commit them.
- The overlay binds to `127.0.0.1` by default. If you expose it, set
  `overlay.token` and use a tunnel or reverse proxy.
- Use `dry_run: true` or **Simulate** to test moderation without affecting real
  viewers.
- The bot acts with the permissions of the account whose token you provide.
  Grant only the scopes you need.

---

## Languages

**Turkish Support** is built in: the Studio interface and the offline guide are
available in English and Turkish. Switch language from the top bar or Settings.

## License

MIT — see [LICENSE](LICENSE).
