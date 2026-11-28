# InteractiveTwitchChat — Documentation

InteractiveTwitchChat is used entirely through the **Studio**, a local desktop
app with a block editor and an optional English-like language. You do not need
to write Python to use it. Read the [README](README.md) for installation and a
first tour; read the in-app **Guide** (Studio → *Guide*, or `/docs/` on the
local server) for the task-oriented, bilingual walkthrough with search.

This file is the **technical reference** for the parts that power the Studio:
the configuration file, the rule engine, the overlay and OBS protocols, the
internal HTTP API and the Python library. The Python API sections are optional
and aimed at people who want to script or extend the tool.

**Contents**

**Studio:** [The Studio (no code)](#the-studio-no-code) ·
[Simple language](#the-simple-language) · [Guide site](#the-guide-site)

1. [How it works](#1-how-it-works)
2. [Configuration reference](#2-configuration-reference)
3. [Rules](#3-rules)
4. [Triggers (the "when")](#4-triggers-the-when)
5. [Actions (the "then")](#5-actions-the-then)
6. [The bot object](#6-the-bot-object)
7. [Chat commands](#7-chat-commands)
8. [Messages and the event bus](#8-messages-and-the-event-bus)
9. [Chat games: raffles and polls](#9-chat-games-raffles-and-polls)
10. [Media queue](#10-media-queue)
11. [OBS integration](#11-obs-integration)
12. [The overlay](#12-the-overlay)
13. [Simulation and testing](#13-simulation-and-testing)
14. [Recipes](#14-recipes)
15. [Troubleshooting & FAQ](#15-troubleshooting--faq)
16. [Architecture notes](#16-architecture-notes)

---

## The Studio (no code)

The Studio is the main interface. It is a local web app served by aiohttp on
`127.0.0.1:8766` and shown in a native pywebview window, falling back to a
Chromeless Edge/Chrome window and finally to your normal browser.

```bash
python studio.py                 # native window, falls back to the browser
python studio.py --browser       # always use the browser
python studio.py --no-browser    # server only (prints the URL)
python studio.py --port 9000 --data-dir ./data
```

The packaged build behaves the same; double-clicking
`InteractiveTwitchChat\InteractiveTwitchChat.exe` opens the native window. Ship
the whole folder: the build is deliberately *onedir*, because a onefile build
extracts itself to a temp directory on every start and fails with "cannot
create temp files" on locked-down Windows machines.

### Pages

| Page | What it does |
|---|---|
| **Editor** | Blockly workspace. Rules are `rule` blocks; each has a `when` slot (condition) and a `do` slot (action chain). Validation runs as you edit. |
| **Code** | The Simple language editor (English-like syntax). Same engine as the blocks; compiles to the same rules. Line-numbered, with inline issues. |
| **Dashboard** | Start/stop the bot, watch live chat events, simulate 1–10000 messages, run one test message. |
| **Media** | Upload/list/delete files used by `play media`, `show image` and overlay blocks (300 MB per file). |
| **Logs** | Live SSE stream of the bot log with level filters. |
| **Settings** | Twitch, OBS, overlay, media, commands, TTS — the same fields as `config.yaml`. |
| **Help** | Searchable catalog of every block, grouped by category, plus placeholder reference. |

The **mode chip** in the top bar shows whether the project currently runs on
**Blocks** or the **Simple language**, and switches between them. The choice is
remembered in `program.json`. A **Guide** button opens the local documentation
site (`/docs/`).

Language (EN/TR) and theme (dark/light) are in the bottom-left corner and are
remembered (`ui.json` plus `localStorage`).

### Block categories

Rules · Conditions · Chat · Moderation · Overlay · OBS · Games and polls ·
Variables · Control · Advanced.

Conditions include always, keyword/command, user role, first message, message
length, nth message, random chance, burst, cooldown, once per user, variable
comparison, and AND/OR/NOT. Actions cover replies and chat sends, all
moderation calls, overlay text/alerts/images/media/clear, OBS scene and source
control, OBS text, giveaways and polls, media queue, TTS, variables, repeat/
branch/wait, HTTP requests, raw OBS calls and a Python escape hatch. The
compiler lives in `itc/studio/compiler.py`; each block maps 1:1 to an object
from `itc.triggers` / `itc.actions` / `itc.studio.extras`.

### The Simple language

The Code page uses a small, indentation-based language (`itc/studio/dsl.py`)
designed for people who know English but no programming. The whole grammar
fits on one screen:

```text
when message is "!dance"
    play media "dance.mp4"

when message count is 1000
    show alert "{name} sent message #1000" titled "BAN HAMMER"
    ban the author

when message says "hype" at most once every 10 seconds
    show text "HYPE {name}" for 2 seconds

when message says "!giveaway" only once
    start giveaway for 60 seconds keyword "join" with 1 winner
```

* Every rule starts with `when` (the condition) and is followed by one or more
  indented action lines (four spaces).
* Optional header modifiers narrow the trigger: `only once`,
  `at most once every N seconds` (global) and
  `once per user every N seconds`.
* Conditions and actions read as English; strings are in double quotes;
  `{name}`, `{count}` and the other placeholders work exactly as in blocks.
* `repeat N times:` groups actions; `if …:` / `else:` adds a branch.
* Comments start with `#`.

The Code page validates on save and on **Validate**, lists each problem with
its line number, and stores the program in `code.itc`. Switching between the
blocks and the language uses the same compiled `Rule` objects, so behavior is
identical.

### The guide site

`docs/` is a self-contained offline site (no CDN, no build step) served at
`/docs/` by the Studio and bundled into the executable. It has EN/TR tabs, a
dark/light toggle, a sidebar, client-side search (`Ctrl+K`) and chapters for
setup, blocks, the block reference, the Simple language, placeholders, media,
shortcuts and troubleshooting. Open it from **Guide**, or directly at
`http://127.0.0.1:8766/docs/`.

### Data files

The Studio uses the same folder as the CLI: `%APPDATA%\InteractiveTwitchChat`
(or `--data-dir` / `ITC_DATA_DIR`).

| File | Contents |
|---|---|
| `config.yaml` | Bot configuration (secrets stay here; git-ignore it). |
| `program.json` | Blockly workspace + program metadata (`meta.mode` is `blocks` or `dsl`). Saving recompiles and, when the bot is running, atomically replaces the live rules. |
| `code.itc` | Simple-language source, saved by the Code page. |
| `ui.json` | Last page, theme and language. |
| `media/` | Uploaded media. |
| `logs/` | Rotating logs shown on the Logs page. |
| `webview/`, `browser-profile/` | Local window profile, so restricted machines do not need a writable temp folder. |

`program.json` stores the raw Blockly serialization, so a Studio program can be
opened, edited and re-saved without losing block positions or disabled blocks.
Invalid workspaces are rejected with per-block issues (`blockId`, `code`,
`message`, `params`) and the previously working program keeps running. The
Simple language reports the same issues with a `line` number instead of a
`blockId`.

### HTTP API

The UI is a thin client over JSON endpoints (all local, no auth — bind to
`127.0.0.1` only):

| Method + path | Purpose |
|---|---|
| `GET /health` | Liveness + port. |
| `GET /api/state` | Bot status, config summary, program mode/rule count, OBS/overlay state. |
| `GET/POST /api/config` | Read/write `config.yaml` fields. |
| `GET/POST /api/program` | Read/save the block workspace; POST validates and hot-applies. |
| `POST /api/program/validate` | Compile only, return issues. |
| `POST /api/program/test` | Run one synthetic message through the program (accepts `workspace` or `source`). |
| `GET/POST /api/code` | Read/save the Simple-language source; compiles to rules. |
| `GET/POST /api/mode` | Read/switch `blocks` ↔ `dsl`. |
| `POST /api/bot/start`, `/api/bot/stop` | Session control. |
| `GET /api/logs` | Recent log lines. |
| `GET /api/events` | SSE: state, log and chat-feed events. |
| `GET /api/media`, `POST /api/media/upload`, `/api/media/delete` | Media library. |
| `POST /api/ui` | Persist theme/language/page. |
| `POST /api/open` | Open the data folder, docs or the overlay (`{target}`); `/api/quit` exits. |

---

## 1. How it works

```
Twitch IRC ──► TwitchChat ──► InteractiveBot.handle_message
                                  │
                                  ├─► EventBus: "message"
                                  ├─► Raffle/Poll entry hooks
                                  ├─► RuleBook.dispatch: trigger → action
                                  └─► CommandRegistry.handle: !command
                                             │
              ┌──────────────────────────────┼───────────────────────────┐
              ▼                              ▼                           ▼
        Twitch Helix API              OBS WebSocket v5            Overlay HTTP server
      (ban/timeout/announce)       (scenes, sources, media)     (SSE → browser source)
```

Every chat message goes through the same pipeline, whether it came from Twitch
or from the simulator. Rules and commands are independent: a message can fire
several rules and still be a command.

A rule is a **trigger** plus an **action**. The Studio normally creates these
for you — from blocks or from the Simple language — and hot-swaps them into the
running bot; the Python form exists for scripting and extension:

```python
from itc.actions import ban_author
from itc.triggers import NthMessage

bot.rules.add(NthMessage(1000), ban_author("The 1000th message"))
# or the shorthand:
bot.rules.nth(1000, ban_author("The 1000th message"))
```

The action receives an `ActionContext` with the bot, the message and the
trigger. Actions are plain async code, so anything Python can do is allowed.
The block compiler (`itc/studio/compiler.py`) and the Simple-language parser
(`itc/studio/dsl.py`) both produce the same `Rule` objects.

---

## 2. Configuration reference

`Config.load()` reads YAML, expands `${ENV_VAR}` / `${ENV_VAR:-default}` in every
string, and loads a `.env` next to the config file. Unknown keys are ignored.
Paths in `overlay.assets_dir` / `overlay.media_dir` are resolved relative to the
config file.

### `twitch`

| Key | Default | Meaning |
|---|---|---|
| `channel` | — | Channel to join (no `#`). Required. |
| `bot_username` | — | Account that sends messages; must match the token. Required. |
| `oauth_token` | — | Chat token. `oauth:` prefix optional. Required. |
| `client_id` | `""` | Helix Client ID (moderation, announcements, shoutouts). |
| `client_secret` | `""` | Helix Client Secret (app token). |
| `bot_user_id` | `""` | Optional; detected from the token when needed. |

`client_id` + `client_secret` + a user token are required for moderation calls.
Chat works without them.

### `obs`

| Key | Default | Meaning |
|---|---|---|
| `enabled` | `true` | Connect at startup. |
| `host` / `port` | `127.0.0.1` / `4455` | OBS WebSocket server. |
| `password` | `""` | OBS WebSocket password. |
| `scene` | `Main` | Scene used when auto-creating the media source. |
| `media_source` | `ChatMedia` | Input used by `play_media`. |
| `text_source` | `ChatText` | Input updated by `set_obs_text`. |
| `auto_create_sources` | `true` | Create the media source if it does not exist. |
| `connect_timeout` | `3.0` | Connection timeout in seconds. |

### `overlay`

| Key | Default | Meaning |
|---|---|---|
| `enabled` | `true` | Run the local HTTP server. |
| `host` / `port` | `127.0.0.1` / `8765` | Bind address and port. |
| `assets_dir` | `overlay_assets` | Folder containing `index.html`. |
| `media_dir` | `media` | Folder served at `/media/...`. |
| `open_browser` | `false` | Open the overlay when the bot starts. |
| `volume` | `1.0` | Default overlay volume (0–1). |
| `token` | `""` | If set, `/events` and `POST /api/event` require `?token=...` or `X-Overlay-Token`. |
| `public_url` | `""` | Optional URL printed by `!overlay` (e.g. a tunnel). |

The OBS browser-source URL is always `http://127.0.0.1:<port>/` (with the token
appended if configured).

### `media`

| Key | Default | Meaning |
|---|---|---|
| `enabled` | `true` | Accept new queue items. |
| `default_volume` | `0.8` | Volume when an item does not specify one. |
| `obs_timeout` | `120` | Seconds to wait for OBS "playback ended" before moving on. |
| `queue_size` | `50` | Maximum waiting items; extra items are dropped. |

### `commands`

| Key | Default | Meaning |
|---|---|---|
| `enabled` | `true` | Process `!commands` at all. |
| `prefix` | `!` | Command prefix (single character recommended). |
| `admin_users` | `[]` | Extra logins allowed to use admin commands. |
| `allow_mods` | `true` | Treat channel moderators as admins. |

The broadcaster is always an admin.

### `tts`

| Key | Default | Meaning |
|---|---|---|
| `enabled` | `true` | Allow `speak()` / `!tts`. |
| `voice` | `""` | OS voice name (e.g. `Microsoft David Desktop`). Empty = default. |
| `rate` | `0` | Speaking rate (`-10`..`10` on Windows). |
| `max_chars` | `500` | Text is truncated beyond this. |

### Top level and `logging`

| Key | Default | Meaning |
|---|---|---|
| `dry_run` | `false` | Log moderation calls instead of sending them. |
| `logging.level` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`. |
| `logging.file` | `""` | Optional log file (rotated). |
| `logging.color` | `true` | Colored console output. |

`python run.py --simulate` always forces `dry_run: true`.

---

## 3. Rules

Rules live in `rules.py` (or any file passed with `--rules`). The file may
define either:

```python
def setup(bot):
    bot.rules.keyword("!dance", play_media("dance.mp4"))
```

or, for very simple setups:

```python
from itc.actions import ban_author
from itc.triggers import NthMessage

RULES = [
    (NthMessage(1000), ban_author("1000th message")),
]
```

`setup(bot)` is preferred because it can also register commands and event
handlers. `setup` may be `async def`.

### `RuleBook` API

| Method | Description |
|---|---|
| `add(trigger, action, *, name="", stop=False, priority=0, enabled=True)` | Register a rule. |
| `nth(n, action, **kw)` | Fire once, on the Nth message. |
| `every_nth(n, action, **kw)` | Fire on N, 2N, 3N… |
| `keyword(pattern, action, *, regex=False, ignore_case=True, users=None, **kw)` | Keyword/regex rule. |
| `random(probability, action, **kw)` | Fire with probability `p` per message. |
| `on_message(action, **kw)` | Fire on every message. |
| `remove(rule)` / `clear()` | Remove one/all rules. |
| `get(name)` | Look up a rule by name. |
| `enable(name)` / `disable(name)` | Toggle a rule. |
| `describe()` | List of dicts (used by `!rules`). |
| `rules` | The underlying list of `Rule` objects. |

`Rule` fields: `trigger`, `action`, `name`, `enabled`, `stop`, `priority`,
`fires`, `last_fired`, `metadata`.

**Execution order.** Rules are evaluated by descending `priority`, then by
registration order. All triggers are stateful and are checked for *every*
message (unless an earlier `stop=True` rule ends dispatch), so counters and
cooldowns stay correct even when actions overlap.

**`stop=True`** prevents lower-priority rules from seeing the current message.

**Errors.** An exception in a trigger disables that rule (logged). An
exception in an action is logged and the rule stays enabled. One broken rule
never takes down the bot.

Rules are loaded once at startup. Use `!enable` / `!disable` to toggle them
live; restart the bot to pick up file edits. (`!reload` reloads connected
overlay pages, not Python code.)

---

## 4. Triggers (the "when")

All triggers implement `async check(message) -> bool` and are importable from
`itc.triggers`.

| Trigger | Fires when | Notes |
|---|---|---|
| `KeywordTrigger(pattern, *, regex=False, ignore_case=True, users=None, whole_word=False)` | The message contains/matches `pattern`. | Substring by default. `whole_word=True` adds word boundaries. `users` limits it to logins. |
| `UserTrigger(users, *, include_mods=False)` | The author is in `users`. | `include_mods` also accepts mods and the broadcaster. |
| `EveryNthMessage(n, *, start_at=0)` | Message count is a multiple of `n`. | `.count` holds the running total. |
| `NthMessage(n)` | Exactly once, on message `n`. | `.fired` becomes `True`. |
| `RandomChanceTrigger(p, *, seed=None)` | Each message with probability `p`. | `0 <= p <= 1`. |
| `CooldownTrigger(trigger, seconds, *, global_cooldown=True)` | The inner trigger fires and the cooldown elapsed. | `global_cooldown=False` = per user. |
| `OnceTrigger(trigger)` | The inner trigger matches for the first time. | |
| `BurstTrigger(count, seconds)` | `count` messages arrived within `seconds`. | Resets after firing. |
| `IntervalTrigger(seconds)` | At most once every `seconds`. | Pairs well with `AllTrigger`. |
| `AnyTrigger(*triggers)` | Any child fires. | **All** children are evaluated. |
| `AllTrigger(*triggers)` | All children fire for the same message. | Use stateless children (keywords, user filters). |
| `NotTrigger(trigger)` | The child does not fire. | |

Aliases: `every_nth = EveryNthMessage`, `keyword = KeywordTrigger`.

```python
from itc.triggers import (
    AllTrigger, AnyTrigger, BurstTrigger, CooldownTrigger, EveryNthMessage,
    IntervalTrigger, KeywordTrigger, NotTrigger, NthMessage,
    RandomChanceTrigger, UserTrigger,
)

bot.rules.add(KeywordTrigger(r"^!clip\s+\w+", regex=True), play_media("clip.mp4"))
bot.rules.add(AllTrigger(KeywordTrigger("gg"), UserTrigger(["vip"])), show_alert("GG VIP"))
bot.rules.add(NotTrigger(KeywordTrigger("!")), log_message("chat: {content}"))
bot.rules.add(BurstTrigger(15, 5), show_alert("CHAT IS SPAMMING"))
```

**Custom trigger:**

```python
from itc.triggers import Trigger

class SundayTrigger(Trigger):
    name = "SundayTrigger"

    async def check(self, message):
        return message.timestamp.weekday() == 6
```

Triggers may keep state; implement `reset()` to clear it.

---

## 5. Actions (the "then")

All actions are objects with `async run(ctx)`. The factories in
`itc.actions` are what you normally use.

| Action | Effect |
|---|---|
| `send_chat(text)` | Send a chat message. |
| `reply(text)` | Send `@user text`. |
| `ban_author(reason="Chat chaos", duration=None)` | Ban the author; `duration` seconds = timeout. |
| `ban_user(user, reason="Chat chaos")` | Ban a named user. |
| `timeout_author(seconds=600, reason="Chat chaos")` | Time out the author. |
| `timeout_user(user, seconds=600, reason="Chat chaos")` | Time out a named user. |
| `unban_user(user)` | Unban. |
| `delete_message()` | Delete the triggering message. |
| `announce(text, color="primary")` | Highlighted announcement. |
| `shoutout(user)` | Twitch shoutout. |
| `play_media(path, *, kind="auto", source="auto", volume=None, duration=0.0, position="center", title="")` | Queue media (OBS if connected, overlay otherwise). |
| `show_image(url, *, duration=5.0, position="center", size="contain")` | Image on the overlay. |
| `show_video(url, *, duration=0.0, position="center", volume=None)` | Video forced through the overlay. |
| `show_text(text, *, duration=4.0, position="bottom", style="caption")` | Overlay text. |
| `show_alert(text, *, duration=3.0, title="")` | Big overlay alert. |
| `speak(text, *, voice="")` | OS text-to-speech. |
| `obs_scene(scene_name)` | Switch OBS scene. |
| `show_source(name, scene=None)` / `hide_source(name, scene=None)` | Toggle an OBS source. |
| `set_source_visibility(name, visible, scene=None)` | Explicit visibility. |
| `set_obs_text(text, source=None)` | Update an OBS text source. |
| `wait(seconds)` | Pause the sequence. |
| `log_message(template, level=logging.INFO)` | Log to the bot console. |
| `run_method(name, *args, **kwargs)` | Call `bot.<name>(...)` — escape hatch. |
| `sequence(*actions)` | Run actions in order. |
| `random_choice(*actions)` | Run one at random. |
| `callback(fn)` | Wrap `fn(ctx)` (sync or async). |

### Placeholders

`ActionContext.render()` substitutes these in action text:

| Placeholder | Value |
|---|---|
| `{user}` | Author login (lowercase) |
| `{name}`, `{display_name}` | Author display name |
| `{content}`, `{message}` | Message text |
| `{channel}` | Channel name |
| `{count}` | Trigger count (`EveryNth`, cooldowns…) |
| `{n}` | The trigger's `n` (e.g. 1000) |

Unknown placeholders are left as `{unknown}`, and malformed templates are
returned unchanged — an action never crashes the stream over a typo.

### `ActionContext`

| Attribute | Meaning |
|---|---|
| `ctx.bot` | The `InteractiveBot`. |
| `ctx.message` | The `ChatMessage` (may be `None` for manual runs). |
| `ctx.trigger` / `ctx.rule` | The objects that fired. |
| `ctx.extra` | Free-form dict for custom actions (also usable in `render`). |
| `ctx.user`, `ctx.display_name`, `ctx.content` | Shortcuts. |
| `ctx.render(text)` | Placeholder substitution. |

### Custom actions

Function form:

```python
from itc.actions import callback

async def count_clap(ctx):
    ctx.extra["claps"] = ctx.extra.get("claps", 0) + 1
    await ctx.bot.send(f"👏 x{ctx.extra['claps']}")

bot.rules.keyword("!clap", callback(count_clap))
```

Class form:

```python
from itc.actions import Action

class Roll(Action):
    name = "Roll"

    def __init__(self, sides=6):
        self.sides = sides

    async def run(self, ctx):
        import random
        await ctx.bot.send(f"🎲 {random.randint(1, self.sides)}")

bot.rules.keyword("!roll", Roll(20))
```

---

## 6. The bot object

`InteractiveBot` is created by `run.py`, but you can embed it:

```python
import asyncio
from itc import Config, InteractiveBot
from itc.actions import ban_author

async def main():
    bot = InteractiveBot(Config.load("config.yaml"))
    bot.rules.nth(1000, ban_author("1000th message"))
    await bot.run()

asyncio.run(main())
```

### Attributes

| Attribute | Description |
|---|---|
| `bot.config` | The loaded `Config`. |
| `bot.channel` | Channel name without `#`. |
| `bot.rules` | `RuleBook`. |
| `bot.commands` | `CommandRegistry`. |
| `bot.events` | `EventBus`. |
| `bot.api` | `TwitchAPI` (Helix). |
| `bot.obs` | `OBSController`. |
| `bot.overlay` | `OverlayServer`. |
| `bot.media` | `MediaQueue`. |
| `bot.speaker` | `Speaker` (TTS). |
| `bot.chat` | `TwitchChat | None` (None in simulation). |
| `bot.message_count` | Messages seen this session. |
| `bot.uptime` | Seconds since startup. |
| `bot.active_raffle`, `bot.active_poll` | Current game or `None`. |
| `bot.simulating` | True in simulation. |

### Methods

| Method | Description |
|---|---|
| `await bot.send(text, *, reply_to=None)` | Send chat (rate-limited). Returns success. |
| `await bot.ban(user, *, reason="", duration=None, user_id="")` | Ban or timeout. |
| `await bot.unban(user)` | Unban. |
| `await bot.delete_message(message_id)` | Delete a message. |
| `await bot.announce(text, color="primary")` | Announcement. |
| `await bot.shoutout(user)` | Shoutout. |
| `await bot.speak(text, *, voice="")` | TTS. |
| `await bot.start_raffle(*, duration=120, keyword="!join", winners=1)` | Start a raffle. |
| `await bot.draw_raffle()` | Draw now. |
| `await bot.start_poll(question, options, *, duration=120)` | Start a poll. |
| `await bot.end_poll()` | End the poll. |
| `bot.resolve_media_path(path)` | `Path | None` for a local media file. |
| `bot.media_url(path)` | URL path served by the overlay (`""` if outside `media_dir`). |
| `await bot.load_rules(path)` | Load another rules file. |
| `bot.is_admin(message)` | Permission check. |
| `bot.stats()` | Dict of counters/status. |
| `await bot.stop()` | Graceful shutdown. |

### Decorators

```python
@bot.command("hype", admin=False, help="Hype chat", aliases=("h",))
async def hype(ctx):
    await ctx.reply("HYPE 🔥")

@bot.on_message
async def every_message(message):
    if "cheese" in message.content:
        await bot.overlay.play_sound(bot.media_url("cheese.mp3"))
```

`@bot.on_message` handlers are synchronous callbacks that may return a
coroutine; they run for every message, before rules.

### Subsystems

**`bot.overlay`** — `show_media(url, *, kind, volume, duration, position, size,
title)`, `show_image(url, ...)`, `show_text(text, ...)`, `show_alert(text, ...)`,
`play_sound(url, ...)`, `clear()`, `send(event_type, **payload)`,
`open_browser()`. Note `show_media` takes a **URL**; use `bot.media_url(path)`
for local files (or just use `bot.media.enqueue(...)`).

**`bot.media`** — `enqueue(item_or_path, **kwargs)` → bool,
`clear()`, `size`, `current`, `played`.

**`bot.obs`** — `set_scene(name)`, `current_scene()`, `set_source_visible(name,
visible, scene=None)`, `show_source`, `hide_source`, `set_text(text,
source=None)`, `play_media(path, *, volume=1.0, timeout=120)`,
`stop_media()`, `request(name, **fields)` (raw obs-websocket request).
All return `False`/`None` safely when OBS is not connected.

**`bot.api`** — raw Helix helpers: `get_user_id(login)`,
`get_broadcaster_id(channel)`, `ban`, `unban`, `delete_message`, `announce`,
`shoutout`. In dry-run mode calls are logged and return `True`.

---

## 7. Chat commands

Enable with `commands.enabled`. A command is everything after the configured
prefix, split on the first space: `!poll 60 Cats | Dogs` → command `poll`,
`raw_args` `"60 Cats | Dogs"`, `args` `["60", "Cats", "|", "Dogs"]`.

### Registering

```python
@bot.command("roll", usage="roll [sides]", help="Roll a die",
             aliases=("dice",), admin=False)
async def roll(ctx):
    sides = int(ctx.args[0]) if ctx.args and ctx.args[0].isdigit() else 6
    await ctx.reply(f"🎲 {random.randint(1, sides)}")
```

`bot.commands.register(name, handler, *, admin=False, help="", usage="",
aliases=())` is the non-decorator form. Re-registering a name overrides it with
a warning.

### `CommandContext`

| Member | Meaning |
|---|---|
| `ctx.bot` | The bot. |
| `ctx.message` | The triggering `ChatMessage`. |
| `ctx.command` | The `Command` object. |
| `ctx.args` | Whitespace-split arguments. |
| `ctx.raw_args` | Everything after the command name. |
| `ctx.user`, `ctx.display_name` | Author shortcuts. |
| `await ctx.send(text)` | Send chat. |
| `await ctx.reply(text)` | Send `@user text`. |

Admin commands require broadcaster, `commands.admin_users`, or (with
`allow_mods`) a moderator. Non-admins get no response (logged + `command_denied`
event) to avoid drawing attention.

Built-in commands are listed in the [README](README.md#built-in-commands) and
in chat via `!commands`.

---

## 8. Messages and the event bus

`ChatMessage` (from `itc.events`) fields:

`channel`, `user_login`, `content`, `display_name`, `user_id`, `message_id`,
`color`, `tags`, `is_mod`, `is_broadcaster`, `is_vip`, `is_subscriber`,
`is_turbo`, `timestamp`, `emotes`. Properties: `text` (= content), `user`
(= login). `message.mentions(name)` is a convenience substring check.

The event bus is a small async pub/sub. `emit()` never raises and schedules
async handlers as tasks; `await emit_async()` waits for them.

```python
bot.events.on("message", handler)          # handler(payload)
bot.events.on("raffle_started", lambda r: print(r.entry_count))
await bot.events.emit_async("custom", {"x": 1})
```

| Event | Payload |
|---|---|
| `started` / `stopped` | the bot |
| `message` | `ChatMessage` |
| `bot_message` | `str` |
| `chat_connected` / `chat_disconnected` | the bot |
| `rule_added` | `Rule` |
| `rule_fired` | `(rule, message)` |
| `rule_error` | `Rule` |
| `command` / `command_denied` | `(command, message)` |
| `media_queued` / `media_started` / `media_finished` | `MediaItem` |
| `raffle_started` / `raffle_ended` | `Raffle` |
| `raffle_entry` | `(raffle, message)` |
| `poll_started` / `poll_ended` | `Poll` |
| `poll_vote` | `(poll, message, option)` |

Event handlers receive **one** argument (the payload above).

---

## 9. Chat games: raffles and polls

### Raffles

```python
raffle = await bot.start_raffle(duration=120, keyword="!join", winners=1)
raffle.on_winner.append(lambda winners: print(winners))
# or draw early:
winners = await bot.draw_raffle()
```

- Viewers enter with a message equal to the keyword or starting with
  `keyword + " "`; duplicates are ignored.
- `duration=0` means no timer (draw manually with `!draw` / `bot.draw_raffle()`).
- Drawing announces in chat and shows a "RAFFLE WINNER!" overlay alert.
- `raffle.entries` is `{login: ChatMessage}`; `raffle.entry_count` is the count.
- `await raffle.cancel()` closes without a winner.
- Callbacks in `raffle.on_winner` may be sync or async.

Built-in commands: `!raffle [seconds] [keyword] [winners]`, `!draw`,
`!cancelraffle`.

### Polls

```python
poll = await bot.start_poll("What next?", ["Cats", "Dogs"], duration=60)
results = await bot.end_poll()      # [("Cats", 12), ("Dogs", 9)]
```

- Viewers vote with `!vote <option>`. Options match case-insensitively, by
  number (`!vote 1`), or by a unique prefix (`!vote ca`). Votes can be changed.
- `poll.tally()` returns `[(option, votes)]`, highest first.
- `poll.on_finish` callbacks receive the tally.

Built-in commands: `!poll [seconds] question | option | option`, `!vote`,
`!endpoll`.

---

## 10. Media queue

`MediaItem` fields:

| Field | Default | Meaning |
|---|---|---|
| `path` | — | URL or file in `media_dir` (or an absolute path for OBS). |
| `kind` | `auto` | `auto` (from extension), `image`, `video`, `audio`. |
| `source` | `auto` | `auto`, `obs`, `overlay`. |
| `volume` | `None` | 0–1; `None` = `media.default_volume`. |
| `duration` | `0.0` | Seconds (overlay images/text); 0 = play to the end. |
| `title` | `""` | Display title. |
| `position` | `center` | Overlay position. |
| `extra` | `{}` | Free-form. |

```python
from itc.media import MediaItem

await bot.media.enqueue("dance.mp4")                       # auto
await bot.media.enqueue(MediaItem("cat.png", kind="image", duration=5))
await bot.media.enqueue(MediaItem("https://.../clip.mp4", source="overlay"))
```

Behavior:

- Items are played **FIFO**, one at a time (OBS playback waits for the
  `playback ended` event or `media.obs_timeout`).
- `source="auto"` uses OBS for video/audio when connected; images and
  everything else go to the overlay.
- Local files must be inside `media_dir` to be served to the overlay. OBS can
  play any absolute path.
- `queue_size` limits waiting items; `enqueue` returns `False` when full.
- Clearing the queue affects waiting items only; use `bot.obs.stop_media()` to
  stop the current OBS playback.

Supported extensions: video `.mp4 .mov .mkv .webm .avi .m4v .ts`; audio
`.mp3 .wav .ogg .flac .m4a .aac`; images `.png .jpg .jpeg .gif .webp .bmp .svg`.

---

## 11. OBS integration

Requires OBS 28+ and `pip install obsws-python` (included in
`requirements.txt`). Enable **Tools → WebSocket Server Settings**.

At connect, the bot optionally creates `obs.media_source` (an `ffmpeg_source`)
in `obs.scene` if it does not exist (`auto_create_sources: true`). It does not
create the text source — add a **Text (GDI+)** source with the configured name
yourself if you use `set_obs_text`.

```python
await bot.obs.set_scene("Game")
await bot.obs.show_source("ChatMedia")
await bot.obs.set_text("42 messages", source="ChatText")
await bot.obs.play_media(r"C:\clips\fail.mp4", volume=0.7)
await bot.obs.request("TriggerHotkeyByName", hotkeyName="OBSBasic.StartStreaming")
```

- Scene/source names must match OBS exactly (case-sensitive).
- `play_media` sets the local file, restarts playback, and waits for the
  media-ended event.
- If OBS is off, every method logs and returns `False`/`None`; chat and the
  overlay keep working.
- `request(name, **fields)` is the raw escape hatch for any obs-websocket
  request.

---

## 12. The overlay

The overlay is a transparent web page (`overlay_assets/index.html`) served by a
local aiohttp server. Add `http://127.0.0.1:8765/` as an OBS **Browser Source**
(or open it in any browser).

The page connects to `/events` via Server-Sent Events and renders JSON events.

### HTTP endpoints

| Endpoint | Method | Purpose |
|---|---|---|
| `/` | GET | The overlay page. |
| `/health` | GET | `{"ok": true, "clients": N}`. |
| `/events` | GET | SSE stream (token-protected if configured). |
| `/api/state` | GET | Channel, client count, events sent, volume. |
| `/api/event` | POST | Inject an event (token-protected). |
| `/assets/<path>` | GET | Static assets. |
| `/media/<path>` | GET | Files from `media_dir`. |

```bash
curl -X POST http://127.0.0.1:8765/api/event \
  -H "Content-Type: application/json" \
  -d '{"type":"alert","text":"Hello chat","title":"TEST"}'
```

With `overlay.token: "secret"`, add `?token=secret` to the URL (or the
`X-Overlay-Token` header).

### Event types

| `type` | Fields | Rendered as |
|---|---|---|
| `media` | `url`, `kind` (`video`/`image`/`audio`), `volume`, `duration`, `position`, `size`, `title` | Video/image/audio in the overlay's own queue. |
| `text` | `text`, `duration`, `position` (`top`/`center`/`bottom`), `style` (`caption`/`huge`/`quiet`) | Text card. |
| `alert` | `text`, `duration`, `title` | Big pop-up card. |
| `sound` | `url`, `volume` | Audio only. |
| `volume` | `volume` | Sets the default volume. |
| `clear` | — | Clears visuals/texts. |
| `reload` | — | Reloads the page. |
| `hello` | `volume` | Sent by the server on connect. |

Positions for media: `center`, `top`, `bottom`, `left`, `right`, `full`.
`size` is any CSS `object-fit` value (`contain`, `cover`, …).

The overlay queues media of its own, so several `show_image` calls display one
after another. The page uses `textContent` for all chat-provided strings, so
messages cannot inject HTML.

### Remote overlays

By default the server binds to localhost. To use it from another machine:

1. Set `overlay.host: "0.0.0.0"` (or a specific LAN IP) and open the port in
   your firewall.
2. Set a strong `overlay.token`; the URL becomes
   `http://<host>:8765/?token=...`.
3. Prefer a tunnel/VPN over exposing the port to the internet. `POST
   /api/event` lets anyone with the URL display things on your stream.
4. Set `overlay.public_url` if you want `!overlay` to print the external URL.

### Customizing

`overlay_assets/` is yours: edit `index.html`, add images/fonts under
`overlay_assets/assets/` (served at `/assets/...`). Only the stock `index.html`
uses the event schema above; you can write your own page that listens to
`/events`.

The demo panel is available at `http://127.0.0.1:8765/?demo=1`, with buttons
for text, alerts, media, sound and a live server test.

---

## 13. Simulation and testing

```bash
python run.py --simulate          # 1000 fake messages
python run.py --simulate 5000     # more
python run.py --simulate 1000 --speed 0 --no-obs --no-overlay
python run.py --simulate --keep-alive   # stay up after the run
```

Simulation:

- Forces `dry_run`, so bans/timeouts are only logged.
- Feeds synthetic `ChatMessage`s through the real pipeline (events, raffle
  entry, rules, commands).
- Includes random chatters, keyword spam, a streamer message every 250
  messages, and joins raffles/votes in active polls.
- With `--speed 0`, 1000 messages run almost instantly.
- Without `--keep-alive`, the bot shuts down after the last message.

Tests (no credentials needed):

```bash
python -m unittest discover -s tests -v
# or
python -m pytest -q
```

The suite covers triggers, rule dispatch, IRC parsing and env expansion.

---

## 14. Recipes

### Ban the 1000th message author

```python
bot.rules.nth(1000, sequence(
    send_chat("Message #{count} from {name}!"),
    show_alert("{name} sent #1000", title="BAN HAMMER"),
    ban_author(reason="Sent the 1000th message"),
), name="ban-1000th")
```

Use `every_nth(1000, ...)` to repeat it forever.

### Time out every 5000th message

```python
bot.rules.every_nth(5000, timeout_author(600, "Message #{count}"))
```

### Play a clip on command, with a fallback

```python
async def dance(ctx):
    path = ctx.bot.resolve_media_path("dance.mp4")
    if path:
        await ctx.bot.media.enqueue(MediaItem(str(path)))
    else:
        await ctx.bot.overlay.show_alert("DANCE PARTY", title=ctx.display_name)

bot.rules.keyword("!dance", callback(dance))
```

### Keyword with a cooldown

```python
bot.rules.add(
    CooldownTrigger(KeywordTrigger("hype", whole_word=True), seconds=10),
    sequence(
        show_text("HYPE {name} 🔥", duration=2, position="top"),
        send_chat("HYPE {name} 🔥"),
    ),
)
```

### Spam burst

```python
bot.rules.add(BurstTrigger(15, 5), show_alert("CHAT IS SPAMMING", duration=3))
```

### Random surprise (1% per message)

```python
bot.rules.random(0.01, play_media("surprise.mp4", volume=0.5))
```

### Regex clip command

Named groups are available through the trigger's compiled regex:

```python
from itc.triggers import KeywordTrigger

async def clip(ctx):
    match = ctx.trigger.expression.match(ctx.content)
    name = match.group("name") if match else ""
    await ctx.bot.media.enqueue(f"clips/{name}.mp4")

bot.rules.add(KeywordTrigger(r"^!clip\s+(?P<name>\w+)$", regex=True), callback(clip))
```

### Update an OBS text counter

```python
bot.rules.every_nth(25, set_obs_text("{count} messages in chat"))
```

### Auto-raffle every 200 messages

```python
async def raffle(ctx):
    await ctx.bot.start_raffle(duration=60, keyword="!join", winners=1)

bot.rules.add(EveryNthMessage(200), callback(raffle))
```

### VIP-only keyword

```python
bot.rules.add(
    AllTrigger(KeywordTrigger("gg"), UserTrigger(["alice", "bob"], include_mods=True)),
    show_alert("GG {name}"),
)
```

### Custom command with arguments

```python
@bot.command("clip", admin=True, usage="clip <name>")
async def clip_command(ctx):
    if not ctx.raw_args:
        await ctx.reply("usage: !clip <name>")
        return
    await bot.media.enqueue(MediaItem(f"clips/{ctx.raw_args}.mp4"))
```

### Run code when a raffle starts

```python
bot.events.on("raffle_started", lambda raffle: log.info("Raffle: %s entries so far", raffle.entry_count))
```

### Raw Helix calls

```python
user_id = await bot.api.get_user_id("someviewer")
await bot.api.ban("someviewer", reason="manual", user_id=user_id)
```

---

## 15. Troubleshooting & FAQ

**`Config file not found: config.yaml`** — copy the example:
`cp config.example.yaml config.yaml` (Windows: `copy`). Or pass `--config`.

**`Missing required config value(s)`** — `channel`, `bot_username` and
`oauth_token` are empty; often because `.env` is missing or the variable names
don't match `${...}`.

**Chat connects, bot doesn't speak** — the token must belong to `bot_username`
and include `chat:edit`. Tokens are account-specific; a token for the wrong
account fails auth.

**Bans return 401/403** — moderation needs `client_id` + `client_secret`
(and the right scopes), and the bot must be a moderator. Check the console;
`dry_run: true` will only log.

**Rate limits** — outgoing chat is limited to ~20 messages / 30 s by default.
The queue sleeps rather than dropping messages. Reduce the number of chat
actions if it feels slow.

**Overlay blank** — `/health` should answer; check the bot log for "Overlay
connected". In OBS, use width/height matching your canvas and disable
"Shutdown source when not visible" if you rely on continuous animations.

**Overlay shows old content** — the page caches nothing; press `!reload` or
refresh the browser source. OBS may also cache the page: right-click the source
→ *Refresh cache of current page*.

**Media doesn't appear** — files must be inside `media/` for the overlay. OBS
can use absolute paths, but the file must exist. Check the log for "Media file
not found" or "outside media_dir".

**OBS is not connecting** — check `obs.enabled`, host/port/password, and that
the WebSocket server is enabled. OBS 28+ includes it; older versions need the
obs-websocket plugin.

**`ModuleNotFoundError: obsws_python`** — `pip install obsws-python` (or
`pip install -e ".[obs]"`). OBS features are optional; everything else works.

**TTS is silent** — check `tts.enabled`, the voice name, and the system volume.
On Linux install `espeak`/`espeak-ng`; on macOS `say` is built in.

**Commands are ignored** — check `commands.enabled`, the prefix, and whether
the command is admin-only. Non-admins are ignored silently.

**How do I reload rules?** Restart the bot. `!reload` only refreshes overlay
pages. (`!enable` / `!disable` toggles individual rules live.)

**Multiple bots / multiple channels?** Run one process per channel; each needs
its own config (different overlay port).

---

## 16. Architecture notes

- **No Twitch SDK.** The IRC protocol is implemented directly over aiohttp
  WebSocket with `CAP REQ :twitch.tv/tags twitch.tv/commands`. This keeps the
  dependency surface small and parsing transparent. Reconnects use exponential
  backoff; `PING`/`PONG` is handled; a `RECONNECT` notice triggers a reconnect.
- **Async everywhere.** Chat, HTTP, overlay, games and media run on one asyncio
  loop. Blocking OBS calls run in threads via `asyncio.to_thread`.
- **Rules are isolated.** Trigger/action exceptions are caught per rule, so a
  broken rule (or a disconnected API) cannot stall chat processing.
- **OBS is optional.** Every OBS method degrades to a no-op with a log line.
- **The overlay is independent.** It can run without OBS and without Twitch
  (`--simulate --no-obs`); `/api/event` lets external tools drive it.
- **Secrets stay local.** `config.yaml` and `.env` are git-ignored;
  `Config.to_dict()` masks tokens for any UI/logging use.
- **Path safety.** The overlay server resolves requested paths against its
  roots and refuses traversal outside them.
- **Windows-first TTS.** PowerShell SAPI is used with text passed through
  environment variables (never string-interpolated into the script), avoiding
  injection from chat.

### Package layout

| Module | Responsibility |
|---|---|
| `itc/bot.py` | Orchestration, lifecycle, decorators, helpers. |
| `itc/config.py` | YAML/env loading, typed dataclasses, secret masking. |
| `itc/chat.py` | Twitch IRC WebSocket client. |
| `itc/twitch_api.py` | Helix OAuth/app token, moderation, announcements. |
| `itc/triggers.py` | Composable triggers. |
| `itc/actions.py` | Action base classes, factories, `ActionContext`. |
| `itc/rules.py` | `Rule`, `RuleBook`, dispatch. |
| `itc/commands.py` | Command registry + built-ins. |
| `itc/events.py` | `ChatMessage`, `EventBus`, `RateLimiter`. |
| `itc/media.py` | `MediaItem`, FIFO `MediaQueue`. |
| `itc/obs.py` | obs-websocket v5 wrapper. |
| `itc/overlay.py` | aiohttp HTTP + SSE server. |
| `itc/games.py` | `Raffle`, `Poll`. |
| `itc/tts.py` | OS voice output. |
| `itc/simulate.py` | Fake chat generator. |
| `itc/utils.py` | IRC parsing, env expansion, helpers. |

---

MIT licensed. Have fun, and don't ban the 1000th message if you're the one
typing it. 🎉
