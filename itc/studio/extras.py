"""Extra triggers and actions used by the visual block editor.

Everything here follows the same interfaces as :mod:`itc.triggers` and
:mod:`itc.actions`, so the compiled rules run on the normal rule engine.
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
import re
import textwrap
from typing import TYPE_CHECKING, Any

from ..actions import Action, ActionContext
from ..dicts import coerce_value, render_template
from ..events import ChatMessage
from ..text import UniqueMessageTracker, count_emoji, sentiment
from ..triggers import Trigger

if TYPE_CHECKING:  # pragma: no cover
    from ..bot import InteractiveBot
    from ..triggers import Trigger as TriggerType

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Triggers
# ---------------------------------------------------------------------------

class AlwaysTrigger(Trigger):
    """Fires for every chat message."""

    name = "AlwaysTrigger"

    async def check(self, message: ChatMessage) -> bool:
        return True


class RoleTrigger(Trigger):
    """Fires when the message author has one of the given roles."""

    name = "RoleTrigger"

    def __init__(self, roles: list[str] | set[str]) -> None:
        self.roles = set(roles)

    async def check(self, message: ChatMessage) -> bool:
        for role in self.roles:
            if role == "broadcaster" and message.is_broadcaster:
                return True
            if role == "moderator" and message.is_mod:
                return True
            if role == "vip" and message.is_vip:
                return True
            if role == "subscriber" and message.is_subscriber:
                return True
            if role == "regular" and not (
                message.is_broadcaster or message.is_mod
                or message.is_vip or message.is_subscriber
            ):
                return True
        return False

    def __repr__(self) -> str:
        return f"<RoleTrigger {sorted(self.roles)}>"


class ChatCommandTrigger(Trigger):
    """Fires when a message starts with ``<prefix><name>`` as a command.

    Unlike a plain keyword trigger this requires the command to be the first
    token, and can require the author to be a broadcaster/mod/admin.
    """

    name = "ChatCommandTrigger"

    def __init__(
        self,
        prefix: str,
        command: str,
        *,
        admin_only: bool = False,
        admin_users: list[str] | None = None,
        allow_mods: bool = True,
        names_only: bool = False,
    ) -> None:
        self.prefix = prefix or "!"
        self.command = command.strip().lstrip("!")
        self.admin_only = admin_only
        self.admin_users = {u.lower().lstrip("@") for u in (admin_users or [])}
        self.allow_mods = allow_mods

    async def check(self, message: ChatMessage) -> bool:
        text = message.content.lstrip()
        lowered = text.lower()
        token = self.prefix + self.command
        if lowered.startswith(token.lower()):
            rest = text[len(token):]
        elif lowered.startswith(self.command.lower()):
            # Commands are written without a prefix in the Studio, and the
            # built-in test box sends the text exactly as typed.  Accept the
            # bare command too, but only as a whole word.
            rest = text[len(self.command):]
        else:
            return False
        if rest and not rest[0].isspace():
            return False
        if not self.admin_only:
            return True
        if message.is_broadcaster or message.user_login in self.admin_users:
            return True
        return bool(self.allow_mods and message.is_mod)

    def __repr__(self) -> str:
        return f"<ChatCommandTrigger {self.prefix}{self.command}>"


class FirstMessageTrigger(Trigger):
    """Fires once per user: the first time they speak this session."""

    name = "FirstMessageTrigger"

    def __init__(self) -> None:
        self.seen: set[str] = set()

    def reset(self) -> None:
        self.seen.clear()

    async def check(self, message: ChatMessage) -> bool:
        login = message.user_login
        if not login or login in self.seen:
            return False
        self.seen.add(login)
        return True


class LengthTrigger(Trigger):
    """Fires when the message length is inside ``[minimum, maximum]``."""

    name = "LengthTrigger"

    def __init__(self, minimum: int = 0, maximum: int = 0) -> None:
        self.minimum = max(0, int(minimum))
        self.maximum = max(0, int(maximum))

    async def check(self, message: ChatMessage) -> bool:
        size = len(message.content)
        if self.minimum and size < self.minimum:
            return False
        if self.maximum and size > self.maximum:
            return False
        return True

    def __repr__(self) -> str:
        return f"<LengthTrigger {self.minimum}..{self.maximum}>"


class EventGameTrigger(Trigger):
    """Fires for one named event sent by a connected game through the bridge."""

    name = "EventGameTrigger"

    def __init__(self, event_name: str, user: str = "") -> None:
        self.event_name = event_name.strip().lower()
        self.user = user.strip().lstrip("@").lower()

    async def check(self, message: ChatMessage) -> bool:
        if message.source != "game":
            return False
        if str(message.event_name).lower() != self.event_name:
            return False
        if self.user and message.user_login != self.user:
            return False
        return True

    def __repr__(self) -> str:
        return f"<EventGameTrigger {self.event_name!r} user={self.user!r}>"


class SaidWordTrigger(Trigger):
    """Fires when the microphone (or a pushed phrase) contains one of the words.

    Alternatives are separated with ``|`` or commas and matched as substrings,
    case-insensitively, so ``"jump|hop"`` reacts to both.
    """

    name = "SaidWordTrigger"

    def __init__(self, words: str, *, source: str = "speech") -> None:
        parts = [part.strip().lower()
                 for part in re.split(r"[|,]", words or "")
                 if part.strip()]
        self.phrases = parts
        self.source = source

    async def check(self, message: ChatMessage) -> bool:
        if message.source != self.source:
            return False
        text = (message.content or "").lower()
        return any(phrase in text for phrase in self.phrases)

    def __repr__(self) -> str:
        return f"<SaidWordTrigger {self.phrases!r}>"


class ViewerCountTrigger(Trigger):
    """Compares the current live viewer count (polled from Helix)."""

    name = "ViewerCountTrigger"

    def __init__(self, bot: "InteractiveBot", operator: str, count: int) -> None:
        self.bot = bot
        self.operator = operator
        self.count = int(count)

    async def check(self, message: ChatMessage) -> bool:
        variables = getattr(self.bot, "vars", {})
        if "viewer_count" not in variables:
            return False
        return _compare(variables["viewer_count"], self.operator,
                        str(self.count))

    def __repr__(self) -> str:
        return f"<ViewerCountTrigger {self.operator} {self.count}>"


class TwitchEventTrigger(Trigger):
    """Fires for an EventSub notification (follow, sub, cheer, raid, ...)."""

    name = "TwitchEventTrigger"

    def __init__(self, kind: str, min_value: int = 0) -> None:
        self.kind = kind.strip().lower()
        self.min_value = int(min_value or 0)

    async def check(self, message: ChatMessage) -> bool:
        if self.kind == "cheer":
            # A cheer arrives either as an EventSub notification or as a normal
            # chat message carrying Twitch's ``bits`` tag.
            amount = message.bits
            if amount <= 0 and message.source == "twitch":
                amount = int(_as_number(message.event_value, 0.0))
            if amount <= 0:
                return False
            return self.min_value <= 0 or amount >= self.min_value
        if message.source != "twitch":
            return False
        if str(message.event_name).lower() != self.kind:
            return False
        if self.min_value <= 0:
            return True
        return _as_number(message.event_value, 0.0) >= self.min_value

    def __repr__(self) -> str:
        return f"<TwitchEventTrigger {self.kind} min={self.min_value}>"


class UniqueMessageTrigger(Trigger):
    """Fires when the same text was not seen recently."""

    name = "UniqueMessageTrigger"

    def __init__(self, bot: "InteractiveBot", *, window_seconds: float = 300.0,
                 per_user: bool = False) -> None:
        self.bot = bot
        self.window_seconds = window_seconds
        self.per_user = per_user
        self._tracker = UniqueMessageTracker(
            window_seconds=window_seconds, per_user=per_user)

    async def check(self, message: ChatMessage) -> bool:
        if not str(message.content or "").strip():
            return False
        return self._tracker.check(message.content, message.user_login)

    def reset(self) -> None:
        self._tracker.reset()

    def __repr__(self) -> str:
        return (f"<UniqueMessageTrigger window={self.window_seconds:g} "
                f"per_user={self.per_user}>")


class EmojiCountTrigger(Trigger):
    """Compares the number of emoji in the message."""

    name = "EmojiCountTrigger"

    def __init__(self, operator: str, count: int) -> None:
        self.operator = operator
        self.count = int(count)

    async def check(self, message: ChatMessage) -> bool:
        return _compare(count_emoji(message.content), self.operator,
                        str(self.count))

    def __repr__(self) -> str:
        return f"<EmojiCountTrigger {self.operator} {self.count}>"


class SentimentTrigger(Trigger):
    """Fires when the message has the requested basic sentiment."""

    name = "SentimentTrigger"

    def __init__(self, label: str = "negative") -> None:
        label = str(label or "negative").strip().lower()
        self.label = label if label in ("positive", "negative", "neutral") \
            else "negative"

    async def check(self, message: ChatMessage) -> bool:
        text = str(message.content or "")
        if not text.strip():
            return False
        return sentiment(text) == self.label

    def __repr__(self) -> str:
        return f"<SentimentTrigger {self.label}>"


class AIJudgeTrigger(Trigger):
    """Ask the configured AI a yes/no question about the message.

    This costs a request per message, so pair it with a concrete condition or
    a cooldown.  Any provider error simply means "no".
    """

    name = "AIJudgeTrigger"

    def __init__(self, bot: "InteractiveBot", prompt: str,
                 expected: str = "yes", options: str = "") -> None:
        self.bot = bot
        self.prompt = prompt
        self.expected = str(expected or "yes").strip().lower()
        self.options = [part.strip() for part in
                        str(options or "").replace("|", ",").split(",")
                        if part.strip()]

    def _question(self, message: ChatMessage) -> str:
        text = self.prompt
        replacements = {
            "{message}": message.content,
            "{content}": message.content,
            "{user}": message.display_name,
            "{name}": message.display_name,
        }
        for token, value in replacements.items():
            text = text.replace(token, value)
        if self.options:
            answers = ", ".join(self.options)
            return (
                f"{text}\n\nMessage from {message.display_name}: "
                f"{message.content}\nPossible answers: {answers}. "
                "Answer with exactly one of those words."
            )
        return (
            f"{text}\n\nMessage from {message.display_name}: "
            f"{message.content}\nAnswer with one word: yes or no."
        )

    async def check(self, message: ChatMessage) -> bool:
        if not getattr(self.bot, "ai_enabled", False):
            return False
        client = getattr(self.bot, "ai", None)
        if client is None:
            return False
        try:
            answer = await client.generate(self._question(message),
                                           max_tokens=8)
        except Exception as exc:
            log.warning("AI judge failed: %s", exc)
            return False
        cleaned = " ".join(answer.strip().lower().replace("\n", " ").split())
        if not cleaned:
            return False
        expected = self.expected
        if cleaned == expected:
            return True
        # "yes, that is friendly" and "the answer is yes" both count.
        if cleaned.startswith(expected + " ") or cleaned.startswith(expected + ","):
            return True
        if cleaned.startswith("the answer is " + expected) \
                or cleaned.startswith("answer: " + expected) \
                or cleaned.startswith("answer is " + expected):
            return True
        if not self.options:
            first = cleaned.split()[0].strip(".,!:;")
            return first == expected
        return False

    def __repr__(self) -> str:
        return f"<AIJudgeTrigger {self.prompt[:30]!r}>"


class VariableCompareTrigger(Trigger):
    """Compares a shared variable with a value."""

    name = "VariableCompareTrigger"

    def __init__(self, bot: "InteractiveBot", name: str, operator: str,
                 value: str) -> None:
        self.bot = bot
        self.var_name = name
        self.operator = operator
        self.value = value

    async def check(self, message: ChatMessage) -> bool:
        variables = getattr(self.bot, "vars", {})
        if self.var_name not in variables:
            return False
        left = variables[self.var_name]
        return _compare(left, self.operator, self.value)

    def __repr__(self) -> str:
        return f"<VariableCompareTrigger {self.var_name} {self.operator} {self.value!r}>"


class DictCompareTrigger(Trigger):
    """Checks a named dictionary entry (exists, missing or a comparison).

    ``key`` and ``value`` may contain placeholders such as ``{user}`` and
    ``{words}``; they are rendered against the triggering message.
    """

    name = "DictCompareTrigger"

    def __init__(self, bot: "InteractiveBot", name: str, key: str,
                 operator: str = "exists", value: str = "") -> None:
        self.bot = bot
        self.dict_name = name
        self.key = key
        self.operator = operator
        self.value = value

    async def check(self, message: ChatMessage) -> bool:
        store = getattr(self.bot, "dicts", None)
        if store is None:
            return False
        prefix = getattr(getattr(self.bot.config, "commands", None),
                         "prefix", "!") or "!"
        key = render_template(self.key, message=message, store=store,
                              prefix=prefix)
        exists = store.has(self.dict_name, key)
        if self.operator in ("exists", "is set"):
            return exists
        if self.operator in ("missing", "not set"):
            return not exists
        if not exists:
            return False
        actual = store.get(self.dict_name, key)
        expected = render_template(self.value, message=message, store=store,
                                   prefix=prefix)
        return _compare(actual, self.operator, expected)

    def __repr__(self) -> str:
        return (f"<DictCompareTrigger {self.dict_name}[{self.key}] "
                f"{self.operator} {self.value!r}>")


def _compare(left: Any, operator: str, right: str) -> bool:
    left_num: float | None = None
    right_num: float | None = None
    try:
        left_num = float(left)
        right_num = float(right)
    except (TypeError, ValueError):
        pass

    if left_num is not None and right_num is not None:
        lval: Any = left_num
        rval: Any = right_num
    else:
        lval = str(left).strip().lower()
        rval = str(right).strip().lower()

    if operator == "=":
        return lval == rval
    if operator == "!=":
        return lval != rval
    if operator == ">":
        return lval > rval
    if operator == "<":
        return lval < rval
    if operator == ">=":
        return lval >= rval
    if operator == "<=":
        return lval <= rval
    return False


# ---------------------------------------------------------------------------
# Actions
# ---------------------------------------------------------------------------

def _as_number(value: Any, default: float | None = None) -> float | None:
    try:
        return float(str(value).strip().replace(",", "."))
    except (TypeError, ValueError):
        return default


def split_call_args(text: str) -> list[str]:
    """Split ``a, "b, c", {name}`` on top-level commas.

    Quotes are stripped from each argument; braces are kept so placeholders
    still render inside the called function.
    """
    text = (text or "").strip()
    if text.startswith("(") and text.endswith(")"):
        text = text[1:-1].strip()
    if not text:
        return []
    parts: list[str] = []
    buf: list[str] = []
    quote = ""
    depth = 0
    i = 0
    while i < len(text):
        char = text[i]
        if quote:
            if char == "\\" and i + 1 < len(text):
                buf.append(text[i + 1])
                i += 2
                continue
            if char == quote:
                quote = ""
            else:
                buf.append(char)
            i += 1
            continue
        if char in "\"'":
            quote = char
            i += 1
            continue
        if char in "({[":
            depth += 1
        elif char in ")}]":
            depth = max(0, depth - 1)
        if char == "," and depth == 0:
            parts.append("".join(buf).strip())
            buf = []
            i += 1
            continue
        buf.append(char)
        i += 1
    parts.append("".join(buf).strip())
    return parts


class UserFunctionAction(Action):
    """A user-defined function body, invoked with named arguments.

    Arguments are rendered in the *caller's* context first, then exposed to the
    body as ``{param}`` placeholders.  Nested calls therefore keep working and
    the body can use any action that already supports placeholders.
    """

    name = "UserFunctionAction"

    def __init__(self, fn_name: str, params: list[str],
                 body: Action | None) -> None:
        self.fn_name = fn_name
        self.params = list(params)
        self.body = body

    async def run(self, ctx: ActionContext) -> None:
        if self.body is None:
            return
        args = ctx.extra.get("__call_args__") or {}
        extra = dict(ctx.extra)
        for param in self.params:
            raw = args.get(param, "")
            extra[param] = ctx.render(str(raw))
        local = ActionContext(
            bot=ctx.bot, message=ctx.message, trigger=ctx.trigger,
            rule=ctx.rule, extra=extra,
        )
        await self.body.run(local)

    def __repr__(self) -> str:
        return f"<function {self.fn_name}({', '.join(self.params)})>"


class CallUserFunctionAction(Action):
    """Invoke a :class:`UserFunctionAction` with positional arguments."""

    name = "CallUserFunctionAction"

    def __init__(self, function: UserFunctionAction,
                 args: list[str] | None = None) -> None:
        self.function = function
        self.args = list(args or [])

    async def run(self, ctx: ActionContext) -> None:
        values = {name: (self.args[i] if i < len(self.args) else "")
                  for i, name in enumerate(self.function.params)}
        extra = dict(ctx.extra)
        extra["__call_args__"] = values
        local = ActionContext(
            bot=ctx.bot, message=ctx.message, trigger=ctx.trigger,
            rule=ctx.rule, extra=extra,
        )
        await self.function.run(local)

    def __repr__(self) -> str:
        return f"<call {self.function.fn_name}>"


class ConditionalAction(Action):
    """Run one action when a condition matches, optionally another otherwise."""

    name = "ConditionalAction"

    def __init__(self, condition: Trigger, action: Action | None,
                 else_action: Action | None = None) -> None:
        self.condition = condition
        self.action = action
        self.else_action = else_action

    async def run(self, ctx: ActionContext) -> None:
        if ctx.message is None:
            return
        matched = False
        try:
            matched = await self.condition.check(ctx.message)
        except Exception:
            log.exception("Condition inside an if-block failed")
        chosen = self.action if matched else self.else_action
        if chosen is not None:
            await chosen.run(ctx)


class RepeatAction(Action):
    """Repeat a sequence of actions N times."""

    name = "RepeatAction"

    def __init__(self, times: int, action: Action | None) -> None:
        self.times = max(0, min(int(times), 1000))
        self.action = action

    async def run(self, ctx: ActionContext) -> None:
        if self.action is None:
            return
        for _ in range(self.times):
            await self.action.run(ctx)


class RandomBranchAction(Action):
    """Pick one of several action sequences, weighted by percentage.

    ``RandomBranchAction(first, second)`` keeps the old two-branch behaviour
    (equal chance).  Pass ``branches=[(weight, action), ...]`` for the newer
    percentage block; weights are relative, so 20/30 behaves like 40/60.
    Branches whose weight is zero are never selected.
    """

    name = "RandomBranchAction"

    def __init__(self, first: Action | None = None,
                 second: Action | None = None,
                 seed: int | None = None,
                 branches: list[tuple[float, Action | None]] | None = None
                 ) -> None:
        if branches is None:
            branches = [(50.0, first), (50.0, second)]
        self.branches = [(max(0.0, float(weight)), action)
                         for weight, action in branches]
        self.first = self.branches[0][1] if self.branches else None
        self.second = self.branches[1][1] if len(self.branches) > 1 else None
        self._random = random.Random(seed)

    def _pick(self) -> Action | None:
        usable = [(weight, action) for weight, action in self.branches
                  if action is not None and weight > 0]
        if not usable:
            usable = [(1.0, action) for _, action in self.branches
                      if action is not None]
        if not usable:
            return None
        total = sum(weight for weight, _ in usable)
        pick = self._random.uniform(0, total)
        upto = 0.0
        for weight, action in usable:
            upto += weight
            if pick <= upto:
                return action
        return usable[-1][1]

    async def run(self, ctx: ActionContext) -> None:
        branch = self._pick()
        if branch is not None:
            await branch.run(ctx)


def parse_bridge_args(text: str) -> dict[str, Any]:
    """Parse the argument text of a game-command block.

    ``{"dx": 1}`` becomes that object; ``dx=1, dy=-1`` becomes key/value pairs;
    anything else is passed as ``{"text": ...}``.  Values are coerced to
    numbers/booleans where possible.
    """
    raw = (text or "").strip()
    if not raw:
        return {}
    if raw.startswith("{") and raw.endswith("}"):
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {"value": parsed}
        except (ValueError, TypeError):
            pass
    args: dict[str, Any] = {}
    for part in split_call_args(raw):
        if "=" not in part:
            continue
        key, value = part.split("=", 1)
        key = key.strip()
        if key:
            args[key] = coerce_value(value.strip())
    if args:
        return args
    return {"text": raw}


class GameCommandAction(Action):
    """Send a command to a connected game (snake, bingo, pixel canvas, ...)."""

    name = "GameCommandAction"

    def __init__(self, command: str, args: str = "") -> None:
        self.command = command
        self.args = args

    async def run(self, ctx: ActionContext) -> None:
        bridge = getattr(ctx.bot, "bridge", None)
        if bridge is None:
            log.warning("Game command %r ignored: no bridge available", self.command)
            return
        name = ctx.render(self.command)
        payload = parse_bridge_args(ctx.render(self.args))
        try:
            await bridge.send(name, **payload)
        except Exception as exc:
            log.warning("Game command %r failed: %s", name, exc)

    def __repr__(self) -> str:
        return f"<GameCommandAction {self.command!r}>"


class AIGenerateAction(Action):
    """Ask the configured AI to generate text and store the answer."""

    name = "AIGenerateAction"

    def __init__(self, bot: "InteractiveBot", prompt: str,
                 save_to: str = "", system: str = "") -> None:
        self.bot = bot
        self.prompt = prompt
        self.save_to = save_to.strip()
        self.system = system

    async def run(self, ctx: ActionContext) -> None:
        client = getattr(ctx.bot, "ai", None)
        if not getattr(ctx.bot, "ai_enabled", False) or client is None:
            log.warning("AI block skipped: enable the AI helper in Settings")
            return
        prompt = ctx.render(self.prompt)
        try:
            answer = await client.generate(prompt, system=ctx.render(self.system))
        except Exception as exc:
            log.warning("AI generation failed: %s", exc)
            answer = ""
        if self.save_to:
            ctx.bot.vars[self.save_to] = answer

    def __repr__(self) -> str:
        return f"<AIGenerateAction save={self.save_to!r}>"


class CanvasDrawAction(Action):
    """Draw one primitive on the overlay canvas."""

    name = "CanvasDrawAction"

    def __init__(self, shape: str = "pixel", color: str = "#a970ff",
                 *, x: str = "0", y: str = "0", width: str = "0",
                 height: str = "0", size: str = "0", text: str = "") -> None:
        self.shape = str(shape or "pixel").lower()
        self.color = color
        self.x = str(x)
        self.y = str(y)
        self.width = str(width)
        self.height = str(height)
        self.size = str(size)
        self.text = text

    async def run(self, ctx: ActionContext) -> None:
        overlay = getattr(ctx.bot, "overlay", None)
        if overlay is None:
            return
        fields = {
            "x": ctx.render(self.x),
            "y": ctx.render(self.y),
            "width": ctx.render(self.width),
            "height": ctx.render(self.height),
            "size": ctx.render(self.size),
            "color": ctx.render(self.color),
            "text": ctx.render(self.text),
        }
        try:
            await overlay.canvas(self.shape, **fields)
        except Exception as exc:
            log.warning("Canvas draw failed: %s", exc)

    def __repr__(self) -> str:
        return f"<CanvasDrawAction {self.shape}>"


class CanvasClearAction(Action):
    """Wipe the overlay canvas."""

    name = "CanvasClearAction"

    async def run(self, ctx: ActionContext) -> None:
        overlay = getattr(ctx.bot, "overlay", None)
        if overlay is not None:
            await overlay.canvas_clear()


class SetVariableAction(Action):
    name = "SetVariableAction"

    def __init__(self, bot: "InteractiveBot", name: str, value: str) -> None:
        self.bot = bot
        self.var_name = name
        self.value = value

    async def run(self, ctx: ActionContext) -> None:
        raw = ctx.render(self.value)
        number = _as_number(raw)
        self.bot.vars[self.var_name] = number if number is not None else raw


class RandomVariableAction(Action):
    """Store a random number in a variable (the "roll a number" action)."""

    name = "RandomVariableAction"

    def __init__(self, bot: "InteractiveBot", name: str, low: str,
                 high: str) -> None:
        self.bot = bot
        self.var_name = name
        self.low = low
        self.high = high

    async def run(self, ctx: ActionContext) -> None:
        try:
            low = float(ctx.render(self.low))
            high = float(ctx.render(self.high))
        except (TypeError, ValueError):
            return
        if high < low:
            low, high = high, low
        if low.is_integer() and high.is_integer():
            value: float | int = random.randint(int(low), int(high))
        else:
            value = round(random.uniform(low, high), 2)
        self.bot.vars[self.var_name] = value


class ChangeVariableAction(Action):
    name = "ChangeVariableAction"

    def __init__(self, bot: "InteractiveBot", name: str, amount: str) -> None:
        self.bot = bot
        self.var_name = name
        self.amount = amount

    async def run(self, ctx: ActionContext) -> None:
        current = _as_number(self.bot.vars.get(self.var_name, 0), 0.0) or 0.0
        delta = _as_number(ctx.render(self.amount), 0.0) or 0.0
        self.bot.vars[self.var_name] = current + delta


class DictSetAction(Action):
    """Write one entry into a named dictionary (optionally only if missing)."""

    name = "DictSetAction"

    def __init__(self, bot: "InteractiveBot", name: str, key: str, value: str,
                 *, default_only: bool = False) -> None:
        self.bot = bot
        self.dict_name = name
        self.key = key
        self.value = value
        self.default_only = default_only

    async def run(self, ctx: ActionContext) -> None:
        store = getattr(ctx.bot, "dicts", None)
        if store is None:
            return
        key = ctx.render(self.key)
        value = coerce_value(ctx.render(self.value))
        if self.default_only:
            store.set_default(self.dict_name, key, value)
        else:
            store.set(self.dict_name, key, value)


class DictChangeAction(Action):
    """Add (or subtract, with a negative amount) from a numeric entry."""

    name = "DictChangeAction"

    def __init__(self, bot: "InteractiveBot", name: str, key: str,
                 amount: str) -> None:
        self.bot = bot
        self.dict_name = name
        self.key = key
        self.amount = amount

    async def run(self, ctx: ActionContext) -> None:
        store = getattr(ctx.bot, "dicts", None)
        if store is None:
            return
        key = ctx.render(self.key)
        delta = _as_number(ctx.render(self.amount), 0.0) or 0.0
        store.increment(self.dict_name, key, delta)


class DictDeleteAction(Action):
    name = "DictDeleteAction"

    def __init__(self, bot: "InteractiveBot", name: str, key: str) -> None:
        self.bot = bot
        self.dict_name = name
        self.key = key

    async def run(self, ctx: ActionContext) -> None:
        store = getattr(ctx.bot, "dicts", None)
        if store is not None:
            store.delete(self.dict_name, ctx.render(self.key))


class DictClearAction(Action):
    """Remove every entry of one dictionary (or all dictionaries)."""

    name = "DictClearAction"

    def __init__(self, bot: "InteractiveBot", name: str = "") -> None:
        self.bot = bot
        self.dict_name = name

    async def run(self, ctx: ActionContext) -> None:
        store = getattr(ctx.bot, "dicts", None)
        if store is not None:
            store.clear(self.dict_name or None)


class HttpRequestAction(Action):
    """Send a GET/POST/PUT/DELETE request (webhooks, custom APIs, ...)."""

    name = "HttpRequestAction"

    def __init__(self, method: str, url: str, *, body: str = "",
                 content_type: str = "application/json", headers: str = "",
                 save_to_var: str = "", timeout: float = 10.0) -> None:
        self.method = method.upper()
        self.url = url
        self.body = body
        self.content_type = content_type
        self.headers = headers
        self.save_to_var = save_to_var
        self.timeout = timeout

    async def run(self, ctx: ActionContext) -> None:
        import aiohttp

        url = ctx.render(self.url)
        if not url:
            return
        headers: dict[str, str] = {}
        if self.headers.strip():
            try:
                parsed = json.loads(ctx.render(self.headers))
                if isinstance(parsed, dict):
                    headers.update({str(k): str(v) for k, v in parsed.items()})
            except (json.JSONDecodeError, ValueError):
                log.warning("HTTP block: headers must be a JSON object")
        body = ctx.render(self.body)
        content_type = self.content_type
        try:
            timeout = aiohttp.ClientTimeout(total=self.timeout)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                kwargs: dict[str, Any] = {"headers": headers}
                if body:
                    kwargs["data"] = body.encode("utf-8")
                    headers.setdefault("Content-Type", content_type)
                async with session.request(self.method, url, **kwargs) as response:
                    text = await response.text()
                    if self.save_to_var:
                        ctx.bot.vars[self.save_to_var] = text
                    log.info("HTTP %s %s -> %s", self.method, url, response.status)
        except Exception as exc:
            log.warning("HTTP block failed (%s %s): %s", self.method, url, exc)


class ObsRequestAction(Action):
    """Send a raw obs-websocket request."""

    name = "ObsRequestAction"

    def __init__(self, request_name: str, fields: str = "") -> None:
        self.request_name = request_name
        self.fields = fields

    async def run(self, ctx: ActionContext) -> None:
        payload: dict[str, Any] = {}
        if self.fields.strip():
            try:
                parsed = json.loads(ctx.render(self.fields))
                if isinstance(parsed, dict):
                    payload = parsed
            except (json.JSONDecodeError, ValueError):
                log.warning("OBS request block: fields must be a JSON object")
                return
        await ctx.bot.obs.request(self.request_name, **payload)


class PythonCodeAction(Action):
    """Advanced escape hatch: run a small Python snippet with ``ctx``."""

    name = "PythonCodeAction"

    def __init__(self, code: str) -> None:
        self.code = textwrap.dedent(code or "")
        # Validate syntax now so broken code is rejected at save time.
        self._compiled = compile(self._wrap(self.code), "<studio-block>", "exec")

    @staticmethod
    def _wrap(code: str) -> str:
        body = textwrap.indent(code, "    ") if code.strip() else "    pass"
        return f"async def __itc_block(ctx):\n{body}\n"

    async def run(self, ctx: ActionContext) -> None:
        namespace: dict[str, Any] = {}
        exec(self._compiled, namespace)  # noqa: S102 - user-authored block
        function = namespace.get("__itc_block")
        if function is not None:
            await function(ctx)


class StartRaffleAction(Action):
    name = "StartRaffleAction"

    def __init__(self, duration: Any, keyword: str, winners: Any) -> None:
        self.duration = duration
        self.keyword = keyword
        self.winners = winners

    async def run(self, ctx: ActionContext) -> None:
        # Duration and winner count may be literals or chat arguments such as
        # {arg1}; resolve them when the rule actually runs.
        try:
            duration = float(ctx.render(str(self.duration)))
        except (TypeError, ValueError):
            duration = 120.0
        try:
            winners = int(float(ctx.render(str(self.winners))))
        except (TypeError, ValueError):
            winners = 1
        keyword = ctx.render(self.keyword).strip() or "join"
        await ctx.bot.start_raffle(
            duration=max(1.0, min(duration, 86400.0)),
            keyword=keyword,
            winners=max(1, min(winners, 100)),
        )


class DrawRaffleAction(Action):
    name = "DrawRaffleAction"

    async def run(self, ctx: ActionContext) -> None:
        await ctx.bot.draw_raffle()


class CancelRaffleAction(Action):
    name = "CancelRaffleAction"

    async def run(self, ctx: ActionContext) -> None:
        raffle = ctx.bot.active_raffle
        if raffle and raffle.active:
            await raffle.cancel()


class StartPollAction(Action):
    name = "StartPollAction"

    def __init__(self, question: str, options: list[str], duration: float) -> None:
        self.question = question
        self.options = options
        self.duration = duration

    async def run(self, ctx: ActionContext) -> None:
        await ctx.bot.start_poll(
            ctx.render(self.question),
            [ctx.render(o) for o in self.options],
            duration=self.duration,
        )


class EndPollAction(Action):
    name = "EndPollAction"

    async def run(self, ctx: ActionContext) -> None:
        await ctx.bot.end_poll()


class ClearOverlayAction(Action):
    name = "ClearOverlayAction"

    async def run(self, ctx: ActionContext) -> None:
        await ctx.bot.overlay.clear()


class ClearMediaAction(Action):
    name = "ClearMediaAction"

    async def run(self, ctx: ActionContext) -> None:
        await ctx.bot.media.clear()


class StopMediaAction(Action):
    name = "StopMediaAction"

    async def run(self, ctx: ActionContext) -> None:
        await ctx.bot.media.clear()
        await ctx.bot.obs.stop_media()


class WaitAction(Action):
    name = "WaitAction"

    def __init__(self, seconds: float) -> None:
        self.seconds = max(0.0, min(float(seconds), 3600.0))

    async def run(self, ctx: ActionContext) -> None:
        await asyncio.sleep(self.seconds)
