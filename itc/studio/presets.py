"""Ready-made programs for both editors (Code presets and Visual presets).

Every preset carries the same rule set twice:

* ``source`` — the simple language ("Code" page) version, and
* ``workspace`` — a Blockly workspace the visual editor can append.

Both forms compile to the same :class:`itc.rules.Rule` objects, so a viewer can
start from a preset in whichever editor they prefer.  Keeping the two versions
side by side also means the test suite can prove they stay valid.
"""

from __future__ import annotations

from typing import Any

# ---------------------------------------------------------------------------
# Blockly workspace helpers
# ---------------------------------------------------------------------------

def _b(type_: str, id_: str, fields: dict[str, Any] | None = None,
       inputs: dict[str, Any] | None = None,
       nxt: dict[str, Any] | None = None) -> dict[str, Any]:
    data: dict[str, Any] = {"type": type_, "id": id_}
    if fields:
        data["fields"] = dict(fields)
    if inputs:
        data["inputs"] = {name: {"block": value}
                          for name, value in inputs.items()}
    if nxt is not None:
        data["next"] = {"block": nxt}
    return data


def _chain(*blocks: dict[str, Any]) -> dict[str, Any]:
    blocks = list(blocks)
    for first, second in zip(blocks, blocks[1:]):
        first["next"] = {"block": second}
    return blocks[0]


def _rule(id_: str, name: str, condition: dict[str, Any],
          *actions: dict[str, Any], x: int = 48, y: int = 48) -> dict[str, Any]:
    return {
        "type": "itc_rule",
        "id": id_,
        "x": x,
        "y": y,
        "fields": {"NAME": name},
        "inputs": {
            "CONDITION": {"block": condition},
            "DO": {"block": _chain(*actions)},
        },
    }


def _workspace(*rules: dict[str, Any]) -> dict[str, Any]:
    return {"blocks": {"languageVersion": 0, "blocks": list(rules)}}


def _always(id_: str) -> dict[str, Any]:
    return _b("cond_always", id_)


def _command(id_: str, command: str, who: str = "everyone") -> dict[str, Any]:
    return _b("cond_command", id_, {"COMMAND": command, "WHO": who})


def _dict_cond(id_: str, name: str, op: str, value: str = "0") -> dict[str, Any]:
    return _b("cond_dict", id_, {
        "DICT": name, "KEY": "{user}", "OP": op, "VALUE": value,
    })


# ---------------------------------------------------------------------------
# 1. Word budget — the dictionary showcase
# ---------------------------------------------------------------------------

WORD_BUDGET_CODE = """\
# Every viewer starts with 100 words. Each message spends its own word count.
when every message
    set default in dict "budget" key "{user}" to 100
    change dict "budget" key "{user}" by -{words}
    if dict "budget" key "{user}" is at most 0:
        reply "{name} ran out of words! The counter resets to 100."
        set dict "budget" key "{user}" to 100

# Anyone can check the remaining budget.
when command "!budget"
    reply "{name}, you have {dict.budget.{user}} words left."

# Moderators can hand everyone a fresh budget.
when command "!resetbudget" for admins
    clear dict "budget"
    announce "Word budgets reset for everyone." as green
"""

WORD_BUDGET_WORKSPACE = _workspace(
    _rule(
        "wb-rule-spend", "Word budget",
        _always("wb-always"),
        _b("act_dict_default", "wb-default",
           {"DICT": "budget", "KEY": "{user}", "VALUE": "100"}),
        _b("act_dict_change", "wb-change",
           {"DICT": "budget", "KEY": "{user}", "AMOUNT": "-{words}"}),
        _b("act_if", "wb-if",
           inputs={
               "CONDITION": _dict_cond("wb-cond", "budget", "<=", "0"),
               "DO": _chain(
                   _b("act_reply", "wb-reply",
                      {"TEXT": "{name} ran out of words! The counter resets "
                               "to 100."}),
                   _b("act_dict_set", "wb-reset",
                      {"DICT": "budget", "KEY": "{user}", "VALUE": "100"}),
               ),
           }),
        y=48,
    ),
    _rule(
        "wb-rule-check", "Check word budget",
        _command("wb-cmd-budget", "budget"),
        _b("act_reply", "wb-reply-check",
           {"TEXT": "{name}, you have {dict.budget.{user}} words left."}),
        y=430,
    ),
    _rule(
        "wb-rule-reset", "Reset word budgets",
        _command("wb-cmd-reset", "resetbudget", "admin"),
        _b("act_dict_clear", "wb-clear", {"DICT": "budget"}),
        _b("act_announce", "wb-announce",
           {"TEXT": "Word budgets reset for everyone.", "COLOR": "green"}),
        y=610,
    ),
)


# ---------------------------------------------------------------------------
# 2. Loyalty points
# ---------------------------------------------------------------------------

LOYALTY_CODE = """\
# One point per viewer per minute of chatting.
when every message once per user every 60 seconds
    change dict "points" key "{user}" by 1

when command "!points"
    reply "{name}, you have {dict.points.{user}} points."

# Spend 10 points and get a shout-out.
when command "!spend"
    if dict "points" key "{user}" is at least 10:
        change dict "points" key "{user}" by -10
        announce "{name} spent 10 points!" as purple
    else:
        reply "You need 10 points first, {name}."
"""

LOYALTY_WORKSPACE = _workspace(
    _rule(
        "lp-rule-award", "Award points",
        _b("cond_cooldown", "lp-cooldown",
           {"SECONDS": "60", "PER_USER": "TRUE"},
           {"INNER": _always("lp-always")}),
        _b("act_dict_change", "lp-award",
           {"DICT": "points", "KEY": "{user}", "AMOUNT": "1"}),
        y=48,
    ),
    _rule(
        "lp-rule-check", "Check points",
        _command("lp-cmd-points", "points"),
        _b("act_reply", "lp-reply",
           {"TEXT": "{name}, you have {dict.points.{user}} points."}),
        y=300,
    ),
    _rule(
        "lp-rule-spend", "Spend points",
        _command("lp-cmd-spend", "spend"),
        _b("act_if", "lp-if",
           inputs={
               "CONDITION": _dict_cond("lp-cond", "points", ">=", "10"),
               "DO": _chain(
                   _b("act_dict_change", "lp-spend",
                      {"DICT": "points", "KEY": "{user}", "AMOUNT": "-10"}),
                   _b("act_announce", "lp-announce",
                      {"TEXT": "{name} spent 10 points!",
                       "COLOR": "purple"}),
               ),
               "ELSE": _b("act_reply", "lp-fail",
                          {"TEXT": "You need 10 points first, {name}."}),
           }),
        y=470,
    ),
)


# ---------------------------------------------------------------------------
# 3. First-time welcome (dictionary memory)
# ---------------------------------------------------------------------------

FIRST_TIMER_CODE = """\
# Remember every viewer we greeted and welcome them exactly once.
when every message
    if dict "seen" key "{user}" is missing:
        reply "Welcome, {name}! First message of the stream."
        set dict "seen" key "{user}" to 1
"""

FIRST_TIMER_WORKSPACE = _workspace(
    _rule(
        "ft-rule", "Welcome first-timers",
        _always("ft-always"),
        _b("act_if", "ft-if",
           inputs={
               "CONDITION": _dict_cond("ft-cond", "seen", "missing"),
               "DO": _chain(
                   _b("act_reply", "ft-reply",
                      {"TEXT": "Welcome, {name}! First message of the stream."}),
                   _b("act_dict_set", "ft-remember",
                      {"DICT": "seen", "KEY": "{user}", "VALUE": "1"}),
               ),
           }),
        y=48,
    ),
)


# ---------------------------------------------------------------------------
# 4. Hype meter (shared variable)
# ---------------------------------------------------------------------------

HYPE_CODE = """\
# Count hype messages and celebrate every tenth one.
when message says "hype"
    change variable "hype" by 1
    if variable "hype" is at least 10:
        show alert "HYPE OVERLOAD" for 3 seconds titled "Hype meter"
        set variable "hype" to 0
"""

HYPE_WORKSPACE = _workspace(
    _rule(
        "hm-rule", "Hype meter",
        _b("cond_contains", "hm-cond",
           {"MODE": "word", "TEXT": "hype", "IGNORE_CASE": "TRUE"}),
        _b("act_change_var", "hm-increment",
           {"VAR": "hype", "AMOUNT": "1"}),
        _b("act_if", "hm-if",
           inputs={
               "CONDITION": _b("cond_var", "hm-cond-var",
                               {"VAR": "hype", "OP": ">=", "VALUE": "10"}),
               "DO": _chain(
                   _b("act_show_alert", "hm-alert",
                      {"TEXT": "HYPE OVERLOAD", "DURATION": "3",
                       "TITLE": "Hype meter"}),
                   _b("act_set_var", "hm-reset",
                      {"VAR": "hype", "VALUE": "0"}),
               ),
           }),
        y=48,
    ),
)


# ---------------------------------------------------------------------------
# 5. Spam guard (moderation)
# ---------------------------------------------------------------------------

SPAM_CODE = """\
# Delete links and time the author out.
when message matches "https?://"
    delete message
    timeout the author for 300 seconds because "Links are not allowed"

# Very long messages are treated as walls of text.
when message is longer than 400 once per user every 30 seconds
    delete message
    timeout the author for 60 seconds because "Wall of text"
"""

SPAM_WORKSPACE = _workspace(
    _rule(
        "sg-rule-links", "No links",
        _b("cond_contains", "sg-cond-links",
           {"MODE": "regex", "TEXT": "https?://", "IGNORE_CASE": "TRUE"}),
        _b("act_delete_message", "sg-delete-link"),
        _b("act_timeout_author", "sg-timeout-link",
           {"SECONDS": "300", "REASON": "Links are not allowed"}),
        y=48,
    ),
    _rule(
        "sg-rule-long", "Wall of text",
        _b("cond_cooldown", "sg-cooldown",
           {"SECONDS": "30", "PER_USER": "TRUE"},
           {"INNER": _b("cond_length", "sg-length",
                        {"MIN": "400", "MAX": "0"})}),
        _b("act_delete_message", "sg-delete-long"),
        _b("act_timeout_author", "sg-timeout-long",
           {"SECONDS": "60", "REASON": "Wall of text"}),
        y=390,
    ),
)


# ---------------------------------------------------------------------------
# 6. Command pack (media, alert, OBS scene)
# ---------------------------------------------------------------------------

COMMAND_CODE = """\
# A sound-and-alert command with a global cooldown.
when command "!dance" at most once every 10 seconds
    play media "dance.mp4"
    show alert "Dance time!" for 3 seconds titled "HYPE"

when command "!lurk"
    reply "{name} is now lurking. Take care!"

# Switch the OBS scene (admins only).
when command "!scene" for admins
    switch scene "Starting Soon"
"""

COMMAND_WORKSPACE = _workspace(
    _rule(
        "cp-rule-dance", "!dance",
        _b("cond_cooldown", "cp-cooldown",
           {"SECONDS": "10", "PER_USER": "FALSE"},
           {"INNER": _command("cp-cmd-dance", "dance")}),
        _b("act_play_media", "cp-play",
           {"PATH": "dance.mp4", "SOURCE": "auto", "VOLUME": "80",
            "DURATION": "0", "POSITION": "center", "TITLE": ""}),
        _b("act_show_alert", "cp-alert",
           {"TEXT": "Dance time!", "DURATION": "3", "TITLE": "HYPE"}),
        y=48,
    ),
    _rule(
        "cp-rule-lurk", "!lurk",
        _command("cp-cmd-lurk", "lurk"),
        _b("act_reply", "cp-lurk-reply",
           {"TEXT": "{name} is now lurking. Take care!"}),
        y=360,
    ),
    _rule(
        "cp-rule-scene", "!scene",
        _command("cp-cmd-scene", "scene", "admin"),
        _b("act_obs_scene", "cp-scene", {"SCENE": "Starting Soon"}),
        y=520,
    ),
)


# ---------------------------------------------------------------------------
# 7. Giveaway and poll
# ---------------------------------------------------------------------------

GAME_CODE = """\
# Start a giveaway and draw it later (admins only).
when command "!giveaway" for admins
    start giveaway for 120 seconds keyword "!join" with 2 winners
    announce "Giveaway started! Type !join to enter." as green

when command "!drawwinner" for admins
    draw giveaway

# Quick three-option poll.
when command "!poll" for admins
    start poll "What should we play next?" with "Minecraft", "Valorant", "Just Chatting" for 90 seconds
    announce "Vote now in chat!" as blue
"""

GAME_WORKSPACE = _workspace(
    _rule(
        "gm-rule-giveaway", "Start giveaway",
        _command("gm-cmd-giveaway", "giveaway", "admin"),
        _b("act_raffle_start", "gm-raffle",
           {"DURATION": "120", "KEYWORD": "!join", "WINNERS": "2"}),
        _b("act_announce", "gm-announce",
           {"TEXT": "Giveaway started! Type !join to enter.",
            "COLOR": "green"}),
        y=48,
    ),
    _rule(
        "gm-rule-draw", "Draw giveaway",
        _command("gm-cmd-draw", "drawwinner", "admin"),
        _b("act_raffle_draw", "gm-draw"),
        y=310,
    ),
    _rule(
        "gm-rule-poll", "Start poll",
        _command("gm-cmd-poll", "poll", "admin"),
        _b("act_poll_start", "gm-poll",
           {"QUESTION": "What should we play next?",
            "OPTIONS": "Minecraft | Valorant | Just Chatting",
            "DURATION": "90"}),
        _b("act_announce", "gm-poll-announce",
           {"TEXT": "Vote now in chat!", "COLOR": "blue"}),
        y=450,
    ),
)


# ---------------------------------------------------------------------------
# 8. Milestone celebrations
# ---------------------------------------------------------------------------

MILESTONE_CODE = """\
# Celebrate every 100 messages.
when every 100 messages
    show text "Message #{count} from {name}!" for 4 seconds at top as caption
    if randomly 20%:
        announce "Milestone reached! Thanks for chatting." as orange

# The 1000th message gets a special alert.
when message count is 1000
    show alert "{name} sent the 1000th message!" titled "MILESTONE"
"""

MILESTONE_WORKSPACE = _workspace(
    _rule(
        "ms-rule-100", "Every 100 messages",
        _b("cond_nth", "ms-cond-100", {"N": "100", "MODE": "every"}),
        _b("act_show_text", "ms-text",
           {"TEXT": "Message #{count} from {name}!", "DURATION": "4",
            "POSITION": "top", "STYLE": "caption"}),
        _b("act_if", "ms-if",
           inputs={
               "CONDITION": _b("cond_random", "ms-random",
                               {"PERCENT": "20"}),
               "DO": _b("act_announce", "ms-announce",
                        {"TEXT": "Milestone reached! Thanks for chatting.",
                         "COLOR": "orange"}),
           }),
        y=48,
    ),
    _rule(
        "ms-rule-1000", "1000th message",
        _b("cond_nth", "ms-cond-1000", {"N": "1000", "MODE": "exactly"}),
        _b("act_show_alert", "ms-alert",
           {"TEXT": "{name} sent the 1000th message!",
            "DURATION": "5", "TITLE": "MILESTONE"}),
        y=450,
    ),
)


# ---------------------------------------------------------------------------
# 9. Random reward
# ---------------------------------------------------------------------------

REWARD_CODE = """\
# A small surprise for active chatters.
when randomly 5%
    change dict "points" key "{user}" by 5
    reply "Lucky! {name} earned 5 points."
"""

REWARD_WORKSPACE = _workspace(
    _rule(
        "rw-rule", "Random reward",
        _b("cond_random", "rw-cond", {"PERCENT": "5"}),
        _b("act_dict_change", "rw-points",
           {"DICT": "points", "KEY": "{user}", "AMOUNT": "5"}),
        _b("act_reply", "rw-reply",
           {"TEXT": "Lucky! {name} earned 5 points."}),
        y=48,
    ),
)


# ---------------------------------------------------------------------------
# Catalogue
# ---------------------------------------------------------------------------

PRESETS: list[dict[str, Any]] = [
    {
        "id": "word_budget",
        "name": {"en": "Word budget", "tr": "Kelime bütçesi"},
        "description": {
            "en": "Give every viewer 100 words, subtract what they spend and "
                  "reset when the budget runs out.",
            "tr": "Her izleyiciye 100 kelime tanımlayın, harcadıklarını düşün "
                  "ve bütçe bitince sıfırlayın.",
        },
        "source": WORD_BUDGET_CODE,
        "workspace": WORD_BUDGET_WORKSPACE,
    },
    {
        "id": "loyalty_points",
        "name": {"en": "Loyalty points", "tr": "Sadakat puanı"},
        "description": {
            "en": "One point per viewer per minute plus !points and !spend.",
            "tr": "Her izleyiciye dakikada bir puan; ayrıca !points ve !spend.",
        },
        "source": LOYALTY_CODE,
        "workspace": LOYALTY_WORKSPACE,
    },
    {
        "id": "first_timer",
        "name": {"en": "First-time welcome", "tr": "İlk mesaj karşılaması"},
        "description": {
            "en": "Remember who said hello and greet each viewer only once.",
            "tr": "Kimin merhaba dediğini hatırla ve her izleyiciyi yalnızca "
                  "bir kez karşıla.",
        },
        "source": FIRST_TIMER_CODE,
        "workspace": FIRST_TIMER_WORKSPACE,
    },
    {
        "id": "hype_meter",
        "name": {"en": "Hype meter", "tr": "Hype ölçer"},
        "description": {
            "en": "Count hype messages and fire a celebration every tenth one.",
            "tr": "Hype mesajlarını say ve her onuncuda kutlama göster.",
        },
        "source": HYPE_CODE,
        "workspace": HYPE_WORKSPACE,
    },
    {
        "id": "spam_guard",
        "name": {"en": "Spam guard", "tr": "Spam koruması"},
        "description": {
            "en": "Remove links and timeout walls of text automatically.",
            "tr": "Bağlantıları sil ve uzun mesajları otomatik zaman aşımına uğrat.",
        },
        "source": SPAM_CODE,
        "workspace": SPAM_WORKSPACE,
    },
    {
        "id": "command_pack",
        "name": {"en": "Command pack", "tr": "Komut paketi"},
        "description": {
            "en": "!dance with a cooldown, !lurk and an admin !scene command.",
            "tr": "Bekleme süreli !dance, !lurk ve yöneticiye özel !scene.",
        },
        "source": COMMAND_CODE,
        "workspace": COMMAND_WORKSPACE,
    },
    {
        "id": "giveaway_poll",
        "name": {"en": "Giveaway & poll", "tr": "Çekiliş ve anket"},
        "description": {
            "en": "Admin commands to start a giveaway, draw it and run a poll.",
            "tr": "Çekiliş başlatmak, çekmek ve anket açmak için yönetici komutları.",
        },
        "source": GAME_CODE,
        "workspace": GAME_WORKSPACE,
    },
    {
        "id": "milestone",
        "name": {"en": "Milestone celebrations", "tr": "Kilometre kutlamaları"},
        "description": {
            "en": "Celebrate every 100 messages and make the 1000th special.",
            "tr": "Her 100 mesajı kutla, 1000. mesajı özel yap.",
        },
        "source": MILESTONE_CODE,
        "workspace": MILESTONE_WORKSPACE,
    },
    {
        "id": "random_reward",
        "name": {"en": "Random reward", "tr": "Rastgele ödül"},
        "description": {
            "en": "A 5% chance per message to hand out bonus points.",
            "tr": "Mesaj başına %5 şansla bonus puan dağıt.",
        },
        "source": REWARD_CODE,
        "workspace": REWARD_WORKSPACE,
    },
]

PRESETS_BY_ID = {preset["id"]: preset for preset in PRESETS}


def presets_payload() -> list[dict[str, Any]]:
    """A JSON-friendly copy of the catalogue for the Studio API."""
    return [
        {
            "id": preset["id"],
            "name": dict(preset["name"]),
            "description": dict(preset["description"]),
            "source": preset["source"],
            "workspace": preset["workspace"],
        }
        for preset in PRESETS
    ]
