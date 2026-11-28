# InteractiveTwitchChat

Make Twitch chat drive your stream — **without writing code**.

InteractiveTwitchChat watches your Twitch chat in real time and runs the rules
you build in the bundled **Studio**: snap blocks together (or write a few lines
of the built-in *Simple language*), press **Save**, and go live. The 1000th
message bans its author, `!dance` plays a video in OBS, chat spam triggers an
alert, viewers enter giveaways and polls — all from a clean local window.

There is no setup file to hand-edit and no Python to learn. Pick a block, pick
what happens, and turn the bot on.

**New here?** Open the built-in guide (Studio → **Guide**, or
`http://127.0.0.1:8766/docs/` while the Studio is open). It is a local,
bilingual site with search — no internet needed, no Notepad.

---

## Two ways to build, one engine

The Studio gives you the same rule engine in two shapes. Switch at any time;
both live in the same project.

### 1. Blocks (default)

Drag blocks on the **Editor** page, Scratch-style:

```text
when chat message is "!dance"
do    play media "dance.mp4"

when message count is 1000
do    show alert "{name} sent message #1000" titled "BAN HAMMER"
do    ban the author

when chat says "hype" (once every 10 seconds)
do    show text "HYPE {name}" for 2 seconds
```

*(Illustration only — in the Studio these are blocks you drag, not typed lines.)*

Every trigger, action, moderation call, OBS action, overlay effect, giveaway
and poll is a block, grouped into categories: **Rules**, **Conditions**,
**Chat**, **Moderation**, **Overlay**, **OBS**, **Games and polls**,
**Variables**, **Control** and **Advanced**. The **Help** page lists every
block with a search box.

### 2. Simple language (optional)

If blocks feel slow, the **Code** page offers the *Simple language*: an
English-like, indentation-based syntax designed to be learned in about half an
hour by someone who knows English and nothing about programming.

```text
when message is "!dance"
    play media "dance.mp4"

when message count is 1000
    show alert "{name} sent message #1000" titled "BAN HAMMER"
    ban the author

when message says "hype" at most once every 10 seconds
    show text "HYPE {name}" for 2 seconds
```

The Code page highlights the line with any mistake, lists problems in a panel,
and compiles to exactly the same rules as the blocks — the two editors are
interchangeable. Read the 30-minute walkthrough in the guide under
**Simple language**.

---

## Features

| | |
|---|---|
| **No-code Studio** | Local desktop app with a block editor, a simple-language editor, a dashboard, live logs and settings. English + Turkish, dark + light theme. |
| **Rules engine** | Composable triggers (`keyword`, `every nth`, `random`, `burst`, `cooldown`, regex, user filters, AND/OR/NOT) wired to actions. |
| **Moderation** | Ban, timeout, unban, delete messages, announcements and shoutouts through the Twitch Helix API. |
| **OBS control** | Switch scenes, show/hide sources, update text, play videos through a media source (auto-created). |
| **Browser overlay** | Transparent OBS browser source for videos, images, alerts and sound — works with or without OBS. |
| **Media queue** | FIFO queue for clips; plays in OBS when connected, falls back to the overlay. |
| **Chat games** | Raffles (`!join`, winners shown on stream) and polls (`!vote`). |
| **TTS** | Speaks chat with the OS voice — no extra installs. |
| **Commands** | Built-in admin/user commands, plus your own from the commands page. |
| **Simulation** | Fake chat mode with dry-run moderation, for testing without credentials. |
| **Config** | One commented `config.yaml`, secrets via `.env`, `${VAR}` expansion. |

---

## Running the Studio

### Windows build

Download or build the folder, then run:

```text
InteractiveTwitchChat\InteractiveTwitchChat.exe
```

Ship the **whole folder** (or the zip), not only the `.exe`. The build is a
folder on purpose — a single-file build unpacks itself to a temp directory on
every launch, which fails on locked-down machines with "cannot create temp
files". The folder build starts directly and needs no temp space.

The app opens in a native window. If the native window cannot start (missing
WebView2, restricted profile), it falls back to a Chromeless Edge/Chrome
window, and finally to your normal browser.

### From source

Requirements: **Python 3.10+**, optionally **OBS Studio 28+**.

```bash
git clone <your-fork-url> InteractiveTwitchChat
cd InteractiveTwitchChat

python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS / Linux:
source .venv/bin/activate

pip install -r requirements.txt
python studio.py            # native window (falls back to the browser)
python studio.py --browser  # open in the browser instead
```

The Studio stores your project, config, media and logs in one app-data folder:

```text
%APPDATA%\InteractiveTwitchChat\
├── config.yaml     # Twitch + OBS settings (secrets — never commit)
├── program.json    # your blocks, and which mode you last used
├── code.itc        # your Simple-language program
├── ui.json         # language / theme / window state
├── media\          # your videos, images and sounds
└── logs\
```

Use `--data-dir PATH` (or `ITC_DATA_DIR=...`) to keep it somewhere else, e.g.
on a USB stick. The CLI (`run.py`) reads the same config.

---

## First run

1. **Start the Studio** and open **Settings**.
2. Fill in your channel, bot account and the `oauth:` token (and the
   client ID/secret if you want bans and announcements). Paste into the fields;
   they are written to the local `config.yaml` only.
3. If you use OBS, enable **Tools → WebSocket Server Settings** and match the
   port/password on the Settings page.
4. Add the overlay to OBS as a **Browser Source** pointing at
   `http://127.0.0.1:8765` (the page shows the exact URL). It works with or
   without OBS — the overlay can also be opened in a plain browser.
5. Open **Dashboard**, press **Test** with fake chat to check your rules, then
   **Start**.

Everything in the guide's *Setup* chapter is the same information, with
screenshots-in-words and troubleshooting.

---

## Built-in commands

The prefix is `!` (configurable). Commands marked **admin** are limited to the
broadcaster, `commands.admin_users`, and (by default) mods.

| Command | Who | What |
|---|---|---|
| `!commands`, `!help` | all | List commands |
| `!ping` | all | Liveness check |
| `!count` | all | Messages seen / uptime |
| `!vote <option>` | all | Vote in the active poll |
| `!status` | admin | Chat/OBS/overlay status |
| `!raffle [secs] [keyword] [winners]` | admin | Start a raffle |
| `!draw`, `!cancelraffle` | admin | Draw/cancel raffle |
| `!poll [secs] question \| a \| b` | admin | Start a poll |
| `!endpoll` | admin | End poll and show results |
| `!play <file/url>` | admin | Queue media |
| `!image <file/url> [secs]` | admin | Image on overlay |
| `!text <msg>`, `!alert <msg>` | admin | Overlay text / alert |
| `!tts <msg>` | admin | Speak aloud |
| `!clear`, `!stopmedia` | admin | Clear overlay / stop media |
| `!scene <name>`, `!source <name> <on\|off>` | admin | OBS control |
| `!ban`, `!timeout`, `!unban` | admin | Moderation |
| `!announce <msg>`, `!so <user>` | admin | Announcement / shoutout |
| `!rules`, `!enable`, `!disable` | admin | Inspect/toggle rules |
| `!say <msg>`, `!reload`, `!overlay` | admin | Misc |

---

## Building the Windows executable

```bat
build_exe.bat
:: -> dist\InteractiveTwitchChat\InteractiveTwitchChat.exe
:: -> dist\InteractiveTwitchChat.zip
```

The script creates the virtual environment, installs dependencies plus
PyInstaller/pywebview, and produces a **folder** build (fast, no temp
extraction) and a zip of it. Ship the folder or the zip.

---

## Advanced: the Python API (optional)

You never need this to use the app. The same engine is importable if you want
to script something by hand or extend it. `rules.py` is loaded at startup:

```python
from itc.actions import ban_author, play_media, show_alert, show_text
from itc.triggers import BurstTrigger, CooldownTrigger, KeywordTrigger


def setup(bot):
    bot.rules.nth(1000, ban_author(reason="The 1000th message"))
    bot.rules.keyword("!dance", play_media("dance.mp4"))
    bot.rules.add(
        CooldownTrigger(KeywordTrigger("hype", whole_word=True), seconds=10),
        show_text("HYPE {name}", duration=2),
    )
```

The core library (`itc/`) is unchanged and documented in
[`DOCUMENTATION.md`](DOCUMENTATION.md). The Studio compiles its blocks and
Simple-language code into the very same `Rule` objects through
`itc/studio/compiler.py` and `itc/studio/dsl.py`.

---

## Project layout

```text
InteractiveTwitchChat/
├── studio.py               # Studio desktop entry point
├── run.py                  # CLI: python run.py --simulate
├── rules.py                # optional Python rules (advanced)
├── config.example.yaml     # template (Studio writes config.yaml to app data)
├── .env.example            # template for secrets
├── itc/                    # the library and Studio backend
│   ├── bot.py              # wires everything together
│   ├── triggers.py         # "when" building blocks
│   ├── actions.py          # "then" building blocks
│   ├── rules.py            # trigger + action = rule
│   ├── chat.py             # Twitch IRC over WebSocket
│   ├── twitch_api.py       # Helix moderation API
│   ├── obs.py              # OBS WebSocket v5
│   ├── overlay.py          # local HTTP + SSE server
│   ├── media.py            # media queue
│   ├── games.py            # raffle + poll
│   ├── commands.py         # command registry + built-ins
│   ├── tts.py              # OS text-to-speech
│   ├── simulate.py         # fake chat
│   └── studio/             # Studio backend (server, compiler, DSL, runtime)
├── studio_ui/              # Studio front end (HTML/CSS/JS + Blockly)
├── docs/                   # offline bilingual guide (served at /docs/)
├── overlay_assets/         # index.html + overlay assets
├── media/                  # sample media / README
├── examples/               # drop-in Python rules files
├── tests/                  # unittest suite
├── assets/                 # app icon (.ico + .png)
├── tools/make_icon.py      # regenerates assets/icon.ico + .png
├── InteractiveTwitchChat.spec
├── build_exe.bat           # one-command Windows build
└── DOCUMENTATION.md        # full reference (technical)
```

---

## Development

```bash
python -m unittest discover -s tests -v
```

The core (triggers, rules, IRC parsing, raffles, polls, the block compiler and
the Simple language) has no network dependencies, so the tests run before you
configure Twitch or OBS. CI runs the same command on Python 3.10–3.12 (see
`.github/workflows/tests.yml`).

---

## Troubleshooting

| Problem | Fix |
|---|---|
| The `.exe` closes instantly / "cannot create temp files" | Use the folder build from `dist\InteractiveTwitchChat\` (keep the whole folder), not a lone copied `.exe`. Older onefile builds hit this on locked-down Windows. |
| The window does not appear | Let it fall back to the browser, or run `python studio.py --browser`. The console prints the URL. |
| `Configuration error: ...` | Run `python run.py --validate`. Values must not still say `your_channel`. |
| Chat connects but the bot never talks | Check the token belongs to `bot_username` and has `chat:edit`; the bot must be a mod in the channel. |
| Bans don't happen | Moderation needs `client_id` + `client_secret` and the moderation scopes. Set `dry_run: true` only for testing. |
| Overlay is blank | Open `http://127.0.0.1:8765/health`; look for "Overlay connected" in **Logs**. In OBS, set width/height to your canvas. |
| OBS actions do nothing | Enable WebSocket server in OBS, match host/port/password, and make sure `obs.enabled` is true. |
| Media doesn't play in OBS | Add a media source or let `auto_create_sources: true` create it; set the media source name in config. |
| Port already in use | Change `overlay.port` in `config.yaml`, or reset the Studio port with `--port`. |
| A rule does nothing | The **Issues** panel (blocks) or the problems list (Code) names the exact block/line and the reason. |

Set `logging.level: "DEBUG"` in `config.yaml` (or `--log-level DEBUG`) for
verbose output; **Logs** in the Studio streams it live.

---

## Notes on safety

- `config.yaml` and `.env` hold secrets and are git-ignored. Never commit them.
- The overlay binds to `127.0.0.1` by default. If you expose it, set
  `overlay.token` and use a tunnel/reverse proxy.
- Use `dry_run: true` (or `--simulate`) to test moderation without affecting
  real viewers. Simulation forces dry-run automatically.
- The bot acts with the permissions of the account whose token you provide.
  Give it only the scopes you need.

---

## License

MIT — see [LICENSE](LICENSE).
