# InteractiveTwitchChat

Make Twitch chat drive your stream.

InteractiveTwitchChat listens to your Twitch chat in real time and runs **rules**
you write in plain Python: the 1000th message bans its author, `!dance` plays a
video in OBS, chat spam triggers an alert, viewers enter raffles, and so on.
It also ships a browser overlay, an OBS controller, a media queue, TTS, polls
and a small library of ready-made triggers and actions.

```python
# rules.py — this is the whole "1000th message" idea
bot.rules.nth(
    1000,
    sequence(
        show_alert("{name} sent message #1000", title="BAN HAMMER"),
        ban_author(reason="Sent the 1000th message"),
    ),
)
```

No Twitch account? Run `python run.py --simulate 1000` and watch it work with
fake chat.

**New to all of this?** Read [`gettingstarted.txt`](gettingstarted.txt) — a
plain-language walkthrough from installation to writing your own triggers,
actions, commands and events.

---

## Features

| | |
|---|---|
| **Rules engine** | Composable triggers (`keyword`, `every nth`, `random`, `burst`, `cooldown`, regex, user filters, AND/OR/NOT) wired to actions. |
| **Moderation** | Ban, timeout, unban, delete messages, announcements and shoutouts through the Twitch Helix API. |
| **OBS control** | Switch scenes, show/hide sources, update text, play videos through a media source (auto-created). |
| **Browser overlay** | Transparent OBS browser source for videos, images, alerts and sound — works with or without OBS. |
| **Media queue** | FIFO queue for clips; plays in OBS when connected, falls back to the overlay. |
| **Chat games** | Raffles (`!join`, winners shown on stream) and polls (`!vote`). |
| **TTS** | Speaks chat with the OS voice — no extra installs. |
| **Commands** | Built-in admin/user commands, plus your own with `@bot.command`. |
| **Simulation** | Fake chat mode with dry-run moderation, for testing without credentials. |
| **Config** | One commented `config.yaml`, secrets via `.env`, `${VAR}` expansion. |

## Quick start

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
```

Copy the config and try it with fake chat first:

```bash
cp config.example.yaml config.yaml   # Windows: copy config.example.yaml config.yaml
python run.py --simulate 1000 --speed 0 --no-obs
```

You should see 1000 simulated messages go by, then a ban message for the user
who sent #1000 (dry-run — nobody is actually banned).

### Go live

1. **Create the config:**

   ```bash
   cp config.example.yaml config.yaml
   cp .env.example .env
   ```

2. **Fill in `.env`** (it is git-ignored):

   ```dotenv
   TWITCH_OAUTH_TOKEN=oauth:xxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
   TWITCH_CLIENT_ID=your_client_id
   TWITCH_CLIENT_SECRET=your_client_secret
   OBS_PASSWORD=your_obs_websocket_password
   ```

   - `channel` in `config.yaml` is your Twitch channel name (lowercase), and
     `bot_username` is the account whose token you use.
   - The chat token needs `chat:read` + `chat:edit`. For moderation add
     `moderator:manage:banned_users`, `moderator:manage:chat_messages`,
     `moderator:manage:announcements`, `moderator:manage:shoutouts`.
   - The bot account must be a **moderator** in the channel if it is not the
     broadcaster account.
   - `client_id` / `client_secret` come from
     [dev.twitch.tv/console/apps](https://dev.twitch.tv/console/apps). Chat
     works without them; bans/timeouts/announcements need them.

3. **Enable OBS WebSocket:** OBS → *Tools* → *WebSocket Server Settings* →
   *Enable WebSocket server* (port `4455`), set a password to match `.env`.
   The `obsws-python` package is included in `requirements.txt`; if you skip it,
   the bot still runs and simply ignores OBS actions.

4. **Run:**

   ```bash
   python run.py
   ```

   Add the overlay to OBS as a **Browser Source** with
   `http://127.0.0.1:8765` (the overlay and bot must be on the same machine,
   or see [`DOCUMENTATION.md`](DOCUMENTATION.md#remote-overlays)).

### Verify the setup

```bash
python run.py --validate        # check config.yaml without connecting
python run.py --no-obs          # run chat-only
python run.py --open-overlay    # open the overlay in a browser for testing
```

## Write your rules

Rules live in `rules.py` — a normal Python file with a `setup(bot)` function.
It is loaded at startup; restart the bot after editing.

```python
from itc.actions import (
    ban_author, play_media, show_alert, show_text, timeout_author,
)
from itc.triggers import BurstTrigger, CooldownTrigger, KeywordTrigger


def setup(bot):
    # Ban whoever sends message number 1000 (once).
    bot.rules.nth(1000, ban_author(reason="The 1000th message"))

    # Every 500 messages, time the author out for 10 minutes.
    bot.rules.every_nth(500, timeout_author(600, "Message #{count}"))

    # !dance plays media/dance.mp4 (falls back to the overlay automatically).
    bot.rules.keyword("!dance", play_media("dance.mp4"))

    # "hype" at most once every 10 seconds.
    bot.rules.add(
        CooldownTrigger(KeywordTrigger("hype", whole_word=True), seconds=10),
        show_text("HYPE {name} 🔥", duration=2),
    )

    # 15 messages in 5 seconds → alert.
    bot.rules.add(BurstTrigger(15, 5), show_alert("CHAT IS SPAMMING"))

    # Your own command.
    @bot.command("hype")
    async def hype(ctx):
        await ctx.reply("HYPE 🔥")
```

More runnable recipes: [`examples/`](examples/). Full API reference:
[`DOCUMENTATION.md`](DOCUMENTATION.md).

## Built-in commands

Prefix is `!` (configurable). Commands marked **admin** are limited to the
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

Run `!commands` in chat for the authoritative list.

## Project layout

```text
InteractiveTwitchChat/
├── run.py                  # start here
├── rules.py                # YOUR rules (edit this)
├── config.example.yaml     # copy to config.yaml
├── .env.example            # copy to .env
├── itc/                    # the library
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
│   ├── config.py           # typed config loader
│   └── utils.py            # IRC/env helpers
├── overlay_assets/         # index.html + overlay assets
├── media/                  # your videos/images/sounds (git-ignored)
├── examples/               # drop-in rules files
├── tests/                  # unittest suite
└── DOCUMENTATION.md        # full reference
```

## Development

```bash
python -m unittest discover -s tests -v   # 29 tests, no credentials needed
```

The core (triggers, rules, IRC parsing, raffles, polls) has no network
dependencies, so the tests run before you configure Twitch or OBS. CI runs the
same command on Python 3.10–3.12 (see `.github/workflows/tests.yml`).

## Troubleshooting

| Problem | Fix |
|---|---|
| `Configuration error: ...` | Run `python run.py --validate`. Values must not still say `your_channel`. |
| Chat connects but the bot never talks | Check the token belongs to `bot_username` and has `chat:edit`; the bot must be a mod in the channel. |
| Bans don't happen | Moderation needs `client_id` + `client_secret` and the moderation scopes. Check the console; set `dry_run: true` only for testing. |
| Overlay is blank | Open `http://127.0.0.1:8765/health`; look for "Overlay connected" in the log. In OBS, set width/height to your canvas and enable *Shutdown source when not visible* off. |
| OBS actions do nothing | Enable WebSocket server in OBS, match host/port/password, and make sure `obs.enabled` is true. |
| Media doesn't play in OBS | Add a media source or let `auto_create_sources: true` create it; set the media source name in config. |
| Port already in use | Change `overlay.port` in `config.yaml`. |
| `pip` not found | Use `python -m pip install -r requirements.txt`. |

Set `logging.level: "DEBUG"` in `config.yaml` (or `--log-level DEBUG`) for
verbose output.

## Notes on safety

- `config.yaml` and `.env` hold secrets and are git-ignored. Never commit them.
- The overlay binds to `127.0.0.1` by default. If you expose it, set
  `overlay.token` and use a tunnel/reverse proxy.
- Use `dry_run: true` (or `--simulate`) to test moderation without affecting
  real viewers. Simulation forces dry-run automatically.
- The bot acts with the permissions of the account whose token you provide.
  Give it only the scopes you need.

## License

MIT — see [LICENSE](LICENSE).
