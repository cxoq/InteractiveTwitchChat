"""Extra triggers and actions used by the visual block editor.

Everything here follows the same interfaces as :mod:`itc.triggers` and
:mod:`itc.actions`, so the compiled rules run on the normal rule engine.
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
import textwrap
from typing import TYPE_CHECKING, Any

from ..actions import Action, ActionContext
from ..dicts import coerce_value, render_template
from ..events import ChatMessage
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
        token = self.prefix + self.command
        if not text.lower().startswith(token.lower()):
            return False
        rest = text[len(token):]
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
        key = render_template(self.key, message=message, store=store)
        exists = store.has(self.dict_name, key)
        if self.operator in ("exists", "is set"):
            return exists
        if self.operator in ("missing", "not set"):
            return not exists
        if not exists:
            return False
        actual = store.get(self.dict_name, key)
        expected = render_template(self.value, message=message, store=store)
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
    """Pick one of two action sequences at random."""

    name = "RandomBranchAction"

    def __init__(self, first: Action | None, second: Action | None,
                 seed: int | None = None) -> None:
        self.first = first
        self.second = second
        self._random = random.Random(seed)

    async def run(self, ctx: ActionContext) -> None:
        branch = self._random.choice([self.first, self.second])
        if branch is not None:
            await branch.run(ctx)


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

    def __init__(self, duration: float, keyword: str, winners: int) -> None:
        self.duration = duration
        self.keyword = keyword
        self.winners = winners

    async def run(self, ctx: ActionContext) -> None:
        await ctx.bot.start_raffle(
            duration=self.duration, keyword=self.keyword,
            winners=max(1, self.winners),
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
