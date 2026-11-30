"""A small, English-like rule language for the Studio.

The block editor and this language share the same compiler output: both produce
:class:`itc.rules.Rule` objects, so the running bot does not care which editor
was used.  The grammar is line based and indentation marks action blocks::

    # Greet new chatters
    when message contains "hello"
        reply "Hello {name}! Welcome to the stream."

    # Every 100th message
    every 100 messages
        show text "Message {count} from {name}!" for 3 seconds at top

    # Dance command with a 10 second cooldown
    when command "dance" at most once every 10 seconds
        play media "dance.mp4"
        show alert "Dance time!"

The language is intentionally tiny: conditions live on the rule header, actions
are one per line, and ``repeat`` / ``if`` blocks are the only nesting.  Errors
are reported with line numbers instead of Python tracebacks.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from ..actions import (
    Action,
    SequenceAction,
    announce,
    ban_author,
    ban_user,
    delete_message,
    log_message,
    obs_scene,
    play_media,
    reply,
    send_chat,
    set_obs_text,
    set_source_visibility,
    shoutout,
    show_alert,
    show_image,
    show_text,
    show_video,
    speak,
    timeout_author,
    timeout_user,
    unban_user,
    wait as wait_action,
)
from ..rules import Rule
from ..triggers import (
    AllTrigger,
    AnyTrigger,
    BurstTrigger,
    CooldownTrigger,
    EveryNthMessage,
    KeywordTrigger,
    NotTrigger,
    NthMessage,
    OnceTrigger,
    RandomChanceTrigger,
    Trigger,
    UserTrigger,
)
from .compiler import CompiledProgram, Issue
from .extras import (
    AIGenerateAction,
    AIJudgeTrigger,
    AlwaysTrigger,
    CanvasClearAction,
    CanvasDrawAction,
    CallUserFunctionAction,
    CancelRaffleAction,
    ChangeVariableAction,
    ChatCommandTrigger,
    ClearMediaAction,
    ClearOverlayAction,
    ConditionalAction,
    DictChangeAction,
    DictClearAction,
    DictCompareTrigger,
    DictDeleteAction,
    DictSetAction,
    DrawRaffleAction,
    EmojiCountTrigger,
    EndPollAction,
    EventGameTrigger,
    FirstMessageTrigger,
    GameCommandAction,
    HttpRequestAction,
    LengthTrigger,
    ObsRequestAction,
    PythonCodeAction,
    RandomBranchAction,
    RandomVariableAction,
    RepeatAction,
    SaidWordTrigger,
    SentimentTrigger,
    RoleTrigger,
    SetVariableAction,
    StartPollAction,
    StartRaffleAction,
    StopMediaAction,
    TwitchEventTrigger,
    UniqueMessageTrigger,
    UserFunctionAction,
    VariableCompareTrigger,
    ViewerCountTrigger,
    split_call_args,
)

if TYPE_CHECKING:  # pragma: no cover
    from ..bot import InteractiveBot

log = logging.getLogger(__name__)

LEVELS = {"debug": logging.DEBUG, "info": logging.INFO,
          "warning": logging.WARNING, "error": logging.ERROR}

POSITIONS = ("center", "top", "bottom", "left", "right", "full")
STYLES = ("caption", "huge", "quiet")
SOURCES = ("auto", "obs", "overlay")
COLORS = ("primary", "blue", "green", "orange", "purple")

NUMBER = r"-?\d+(?:[.,]\d+)?"
_QUOTED = r'"((?:[^"\\]|\\.)*)"'
_CASE = r"(\s+(?:ignoring case|matching case))?"


class DslError(Exception):
    def __init__(self, code: str, message: str,
                 *, params: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.params = params or {}


def _require_ai(bot: "InteractiveBot") -> None:
    """AI rules are invalid unless a provider is enabled and approved."""
    if not getattr(bot, "ai_enabled", False):
        raise DslError(
            "ai_not_configured",
            "No existing AI: connect and approve an AI provider in Settings "
            "before using this rule.",
        )


@dataclass
class _Line:
    number: int
    indent: int
    text: str


# ---------------------------------------------------------------------------
# Text helpers
# ---------------------------------------------------------------------------

def _strip_comment(text: str) -> str:
    """Remove ``#`` comments but keep hashes inside quoted strings."""
    quote = ""
    i = 0
    while i < len(text):
        char = text[i]
        if quote:
            if char == "\\":
                i += 2
                continue
            if char == quote:
                quote = ""
        elif char in "\"'":
            quote = char
        elif char == "#":
            return text[:i]
        i += 1
    return text


def _normalise(text: str) -> str:
    return (text.replace("“", '"').replace("”", '"')
            .replace("‘", "'").replace("’", "'"))


def _unescape(value: str) -> str:
    return (value.replace("\\n", "\n").replace("\\t", "\t")
            .replace('\\"', '"').replace("\\\\", "\\"))


def _split_top(text: str, word: str) -> list[str]:
    """Split on ``word`` only outside quoted strings."""
    parts: list[str] = []
    buf: list[str] = []
    quote = ""
    i = 0
    lower = text.lower()
    needle = " " + word.lower() + " "
    while i < len(text):
        char = text[i]
        if quote:
            buf.append(char)
            if char == "\\" and i + 1 < len(text):
                buf.append(text[i + 1])
                i += 2
                continue
            if char == quote:
                quote = ""
            i += 1
            continue
        if char in "\"'":
            quote = char
            buf.append(char)
            i += 1
            continue
        if lower.startswith(needle, i):
            parts.append("".join(buf))
            buf = []
            i += len(needle)
            continue
        buf.append(char)
        i += 1
    parts.append("".join(buf))
    return parts


def _number_value(text: str, what: str = "number") -> float:
    match = re.fullmatch(rf"\s*({NUMBER})\s*(?:%|seconds?|sn)?\s*", text, re.I)
    if not match:
        raise DslError("bad_number", f"Expected a {what} here.",
                       params={"value": text.strip()})
    try:
        return float(match.group(1).replace(",", "."))
    except ValueError:  # pragma: no cover - the regex already guarantees this
        raise DslError("bad_number", f"'{text.strip()}' is not a {what}.",
                       params={"value": text.strip()}) from None


def _num_text(value: float) -> str:
    """Format a parsed number without a pointless ``.0`` suffix."""
    return f"{value:g}"


def _int_value(text: str, what: str = "whole number") -> int:
    value = _number_value(text, what)
    if value != int(value):
        raise DslError("bad_number", f"Expected a {what} here.",
                       params={"value": text.strip()})
    return int(value)


_COMPARISON_OPERATORS = {
    "at least": ">=", "is": "=", "are": "=",
    "at most": "<=", "more than": ">", "less than": "<",
    "exactly": "=", ">=": ">=", "<=": "<=", ">": ">", "<": "<", "=": "=",
}


def _comparison_operator(text: str) -> str:
    return _COMPARISON_OPERATORS.get(text.strip().lower(), ">=")


# ---------------------------------------------------------------------------
# Tokeniser for action lines
# ---------------------------------------------------------------------------

@dataclass
class _Token:
    kind: str          # "word" | "string" | "number" | "symbol"
    value: str


def _tokenise(text: str) -> list[_Token]:
    tokens: list[_Token] = []
    i = 0
    while i < len(text):
        char = text[i]
        if char.isspace():
            i += 1
            continue
        if char in "\"'":
            quote = char
            i += 1
            buf: list[str] = []
            while i < len(text):
                current = text[i]
                if current == "\\" and i + 1 < len(text):
                    buf.append(current)
                    buf.append(text[i + 1])
                    i += 2
                    continue
                if current == quote:
                    break
                buf.append(current)
                i += 1
            if i >= len(text):
                raise DslError("bad_string",
                               "Close the quote at the end of this line.")
            i += 1
            tokens.append(_Token("string", _unescape("".join(buf))))
            continue
        if char in "%,":
            tokens.append(_Token("symbol", char))
            i += 1
            continue
        if char.isdigit() or (char == "-" and i + 1 < len(text)
                              and text[i + 1].isdigit()):
            match = re.match(r"-?\d+(?:[.,]\d+)?", text[i:])
            assert match is not None
            tokens.append(_Token("number", match.group(0).replace(",", ".")))
            i += len(match.group(0))
            continue
        match = re.match(r"[^\s\"'%,]+", text[i:])
        assert match is not None
        tokens.append(_Token("word", match.group(0)))
        i += len(match.group(0))
    return tokens


class _Cursor:
    def __init__(self, tokens: list[_Token]) -> None:
        self.tokens = tokens
        self.index = 0

    def done(self) -> bool:
        return self.index >= len(self.tokens)

    def peek(self) -> _Token | None:
        return self.tokens[self.index] if not self.done() else None

    def peek_word(self, offset: int = 0) -> str:
        index = self.index + offset
        if index >= len(self.tokens):
            return ""
        token = self.tokens[index]
        return token.value.lower() if token.kind == "word" else ""

    def word(self) -> str:
        return self.peek_word()

    def accept(self, *words: str) -> str | None:
        value = self.word()
        if value in words:
            self.index += 1
            return value
        return None

    def expect(self, word: str) -> None:
        if self.accept(word) is None:
            raise DslError("unexpected_word",
                           f"Expected '{word}' here.", params={"value": word})

    def text(self, what: str = "text") -> str:
        """Read a quoted string, or a single bare word (e.g. a file name)."""
        token = self.peek()
        if token and token.kind in ("string", "word"):
            self.index += 1
            return token.value
        raise DslError("missing_text", f"Expected {what} here.")

    def literal(self, what: str = "value") -> str:
        """Read a quoted string, bare word or number (used by dictionary lines)."""
        token = self.peek()
        if token and token.kind in ("string", "word", "number"):
            self.index += 1
            return token.value
        raise DslError("missing_text", f"Expected a {what} here.")

    def number(self, what: str = "number") -> float:
        token = self.peek()
        if token and token.kind == "number":
            self.index += 1
            value = float(token.value)
            self.accept("seconds", "second", "s", "%")
            return value
        raise DslError("bad_number", f"Expected a {what} here.")

    def option(self, values: tuple[str, ...], what: str) -> str:
        value = self.word()
        if value not in values:
            raise DslError("bad_option",
                           f"Choose one of: {', '.join(values)} for {what}.",
                           params={"value": value, "options": list(values)})
        self.index += 1
        return value

    def finish(self) -> None:
        if not self.done():
            raise DslError("unexpected_text",
                           f"Unexpected '{self.tokens[self.index].value}' "
                           "at the end of the line.")


# ---------------------------------------------------------------------------
# Conditions
# ---------------------------------------------------------------------------

_ROLE_WORDS = {
    "admin": "moderator", "mod": "moderator", "moderator": "moderator",
    "sub": "subscriber", "subscriber": "subscriber", "vip": "vip",
    "broadcaster": "broadcaster", "streamer": "broadcaster",
    "regular": "regular", "viewer": "regular",
}

_OPERATORS = (
    ("is greater than", ">"), ("is less than", "<"),
    ("is at least", ">="), ("is at most", "<="),
    ("is not", "!="), ("is exactly", "="), ("is", "="),
)


def _parse_condition(text: str, bot: "InteractiveBot") -> Trigger:
    text = text.strip()
    if not text:
        raise DslError("missing_condition", "Write a condition after 'when'.")

    or_parts = _split_top(text, "or")
    if len(or_parts) > 1:
        return AnyTrigger(*[_parse_condition(part, bot) for part in or_parts])
    and_parts = _split_top(text, "and")
    if len(and_parts) > 1:
        return AllTrigger(*[_parse_condition(part, bot) for part in and_parts])

    lower = text.lower().strip()
    if lower.startswith("not "):
        return NotTrigger(_parse_condition(text[4:], bot))
    if lower.startswith("(") and lower.endswith(")"):
        return _parse_condition(text[1:-1], bot)

    if lower in ("always", "every message", "any message", "anyone speaks"):
        return AlwaysTrigger()

    # --- game bridge events -----------------------------------------
    match = re.fullmatch(
        r'game event\s+"([^"]+)"(?:\s+(?:from|by)\s+"([^"]+)")?', text, re.I)
    if match:
        return EventGameTrigger(match.group(1).strip(), (match.group(2) or "").strip())

    # --- speech -----------------------------------------------------
    match = re.fullmatch(r'i say\s+"([^"]+)"', text, re.I)
    if match:
        return SaidWordTrigger(match.group(1))

    # --- twitch eventsub -------------------------------------------
    match = re.fullmatch(
        rf"viewers?\s+(?:are\s+)?(at least|at most|more than|less than|"
        rf"exactly|is|are|>=|<=|>|<|=)\s+({NUMBER})", lower)
    if match:
        operator = _comparison_operator(match.group(1))
        return ViewerCountTrigger(bot, operator,
                                  _int_value(match.group(2), "viewer count"))
    match = re.fullmatch(r"(?:someone|anyone)\s+(?:subscribes|subs)", lower)
    if match:
        return TwitchEventTrigger("subscribe")
    match = re.fullmatch(
        rf"(?:someone|anyone)\s+(?:subscribes|subs)\s+at\s+tier\s+({NUMBER})",
        lower)
    if match:
        return TwitchEventTrigger(
            "subscribe", _int_value(match.group(1), "subscription tier"))
    match = re.fullmatch(
        rf"(?:a\s+)?raid\s+arrives?(?:\s+with\s+at\s+least\s+({NUMBER})\s+"
        rf"viewers?)?", lower)
    if match:
        minimum = _int_value(match.group(1), "viewer count") \
            if match.group(1) else 0
        return TwitchEventTrigger("raid", minimum)
    match = re.fullmatch(
        rf"(?:someone|anyone)\s+cheers?(?:\s+at\s+least\s+({NUMBER})\s+bits?)?",
        lower)
    if match:
        minimum = _int_value(match.group(1), "bit count") \
            if match.group(1) else 0
        return TwitchEventTrigger("cheer", minimum)

    # --- text helpers ----------------------------------------------
    if lower in ("message is unique", "a unique message", "unique message"):
        return UniqueMessageTrigger(bot)
    match = re.fullmatch(
        rf"(?:the\s+)?emoji\s+count\s+(?:is\s+)?"
        rf"(at least|at most|more than|less than|exactly|>=|<=|>|<|=)\s*"
        rf"({NUMBER})", lower)
    if match:
        return EmojiCountTrigger(
            _comparison_operator(match.group(1)),
            _int_value(match.group(2), "emoji count"))
    match = re.fullmatch(
        r'message feels\s+"(positive|negative|neutral)"', lower)
    if not match:
        match = re.fullmatch(r"message feels (positive|negative|neutral)", lower)
    if match:
        return SentimentTrigger(match.group(1))
    match = re.fullmatch(
        r'ai judges\s+"([^"]+)"'
        r'(?:\s+is\s+"([^"]+)")?'
        r'(?:\s+from\s+"([^"]+)")?', lower)
    if match:
        _require_ai(bot)
        return AIJudgeTrigger(bot, match.group(1), match.group(2) or "yes",
                              match.group(3) or "")
    match = re.fullmatch(
        r'ai says ([\w-]+) to\s+"([^"]+)"'
        r'(?:\s+from\s+"([^"]+)")?', lower)
    if match:
        _require_ai(bot)
        return AIJudgeTrigger(bot, match.group(2), match.group(1),
                              match.group(3) or "")

    # --- message number --------------------------------------------
    match = re.fullmatch(rf"every\s+({NUMBER})\s+messages?", lower)
    if match:
        count = _int_value(match.group(1), "message count")
        if count < 1:
            raise DslError("bad_number", "Message count must be at least 1.")
        return EveryNthMessage(count)
    match = re.fullmatch(rf"(?:message\s+number|message)\s+({NUMBER})", lower)
    if match:
        count = _int_value(match.group(1), "message number")
        if count < 1:
            raise DslError("bad_number", "Message number must be at least 1.")
        return NthMessage(count)
    match = re.fullmatch(
        rf"message\s+count\s+is\s+(every\s+)?({NUMBER})", lower)
    if match:
        count = _int_value(match.group(2), "message count")
        if count < 1:
            raise DslError("bad_number", "Message count must be at least 1.")
        return EveryNthMessage(count) if match.group(1) else NthMessage(count)

    # --- chance / burst --------------------------------------------
    match = re.fullmatch(
        rf"(?:random(?:ly)?|chance(?: of)?)\s*({NUMBER})\s*%?", lower)
    if not match:
        match = re.fullmatch(
            rf"({NUMBER})\s*%\s*(?:chance|of the time)?", lower)
    if match:
        percent = _number_value(match.group(1), "percentage")
        if not 0 <= percent <= 100:
            raise DslError("bad_number", "Chance must be between 0 and 100.")
        return RandomChanceTrigger(percent / 100.0)
    match = re.fullmatch(
        rf"({NUMBER})\s+messages?\s+(?:in|within)\s+({NUMBER})\s+seconds?",
        lower)
    if match:
        count = _int_value(match.group(1), "message count")
        seconds = _number_value(match.group(2), "duration")
        if count < 1 or seconds <= 0:
            raise DslError("bad_number",
                           "A burst needs a positive count and duration.")
        return BurstTrigger(count, seconds)

    # --- first message ---------------------------------------------
    if lower in ("first message", "their first message",
                 "someones first message", "a viewers first message"):
        return FirstMessageTrigger()

    # --- role ------------------------------------------------------
    match = re.fullmatch(
        r"(?:someone|user|viewer)\s+(?:with|has)\s+(?:the\s+)?role\s+(\w+)",
        lower)
    if not match:
        match = re.fullmatch(r"(?:from|by)\s+(?:a\s+)?(\w+)(?:\s+only)?",
                             lower)
    if match and match.group(1) in _ROLE_WORDS:
        return RoleTrigger([_ROLE_WORDS[match.group(1)]])

    # --- command ---------------------------------------------------
    match = re.fullmatch(
        r'(?:command|someone types command|someone says command)\s*'
        r'(?:is\s+)?"([^"]+)"(?:\s+for\s+admins)?', text, re.I)
    if match:
        name = match.group(1).strip()
        if name.startswith("{prefix}"):
            name = name[len("{prefix}"):]
        name = name.lstrip("!")
        if not name:
            raise DslError("bad_command",
                           'Write the command name without the prefix, for '
                           'example "dance".')
        config = bot.config.commands
        return ChatCommandTrigger(
            config.prefix, name,
            admin_only=bool(re.search(r"for\s+admins$", text, re.I)),
            admin_users=list(config.admin_users),
            allow_mods=config.allow_mods,
        )

    # --- from a user ------------------------------------------------
    match = re.fullmatch(r'(?:from|by)\s+(?:user|users)?\s*"([^"]+)"',
                         text, re.I)
    if match:
        users = [part.strip().lstrip("@").lower()
                 for part in re.split(r"[,;]", match.group(1))
                 if part.strip()]
        if not users:
            raise DslError("bad_condition", "Add at least one user name.")
        return UserTrigger(users)

    # --- length -----------------------------------------------------
    match = re.fullmatch(
        rf"message(?:\s+length)?\s+(?:is\s+)?(?:between|from)\s*"
        rf"({NUMBER})\s+(?:to|and)\s+({NUMBER})", lower)
    if match:
        minimum = _int_value(match.group(1), "minimum length")
        maximum = _int_value(match.group(2), "maximum length")
        if minimum > maximum:
            raise DslError("bad_number",
                           "Minimum length cannot exceed maximum.")
        return LengthTrigger(minimum, maximum)
    match = re.fullmatch(
        rf"message(?:\s+length)?\s+(?:is\s+)?"
        rf"(?:longer|bigger)\s+than\s+({NUMBER})", lower)
    if match:
        return LengthTrigger(_int_value(match.group(1), "length"))
    match = re.fullmatch(
        rf"message(?:\s+length)?\s+(?:is\s+)?"
        rf"(?:shorter|smaller)\s+than\s+({NUMBER})", lower)
    if match:
        return LengthTrigger(
            0, max(0, _int_value(match.group(1), "length") - 1))

    # --- text matching ---------------------------------------------
    def _case(match: re.Match[str]) -> bool:
        suffix = (match.group(2) or "").lower()
        return not suffix.strip().startswith("matching")

    match = re.fullmatch(
        r'(?:someone says|chat says|message says|message contains|'
        r'message has)\s+' + _QUOTED + _CASE, text, re.I)
    if match:
        return KeywordTrigger(_unescape(match.group(1)),
                              ignore_case=_case(match))
    match = re.fullmatch(r"message is\s+" + _QUOTED + _CASE, text, re.I)
    if match:
        return KeywordTrigger(
            "^" + re.escape(_unescape(match.group(1))) + "$",
            regex=True, ignore_case=_case(match))
    match = re.fullmatch(r"message starts with\s+" + _QUOTED + _CASE,
                         text, re.I)
    if match:
        return KeywordTrigger("^" + re.escape(_unescape(match.group(1))),
                              regex=True, ignore_case=_case(match))
    match = re.fullmatch(r"message ends with\s+" + _QUOTED + _CASE,
                         text, re.I)
    if match:
        return KeywordTrigger(re.escape(_unescape(match.group(1))) + "$",
                              regex=True, ignore_case=_case(match))
    match = re.fullmatch(r"message is the word\s+" + _QUOTED + _CASE,
                         text, re.I)
    if match:
        return KeywordTrigger(_unescape(match.group(1)), whole_word=True,
                              ignore_case=_case(match))
    match = re.fullmatch(r"message matches(?: regex)?\s+" + _QUOTED,
                         text, re.I)
    if match:
        pattern = _unescape(match.group(1))
        try:
            re.compile(pattern)
        except re.error as exc:
            raise DslError("bad_regex",
                           f"Invalid regular expression: {exc}",
                           params={"value": pattern}) from None
        return KeywordTrigger(pattern, regex=True, ignore_case=True)

    # --- dictionaries -------------------------------------------------
    match = re.fullmatch(
        r'(?:dict|dictionary)\s+"([^"]+)"\s+key\s+"([^"]+)"\s+'
        r'(is missing|does not exist|is not set|exists|is set)', text, re.I)
    if match:
        operator = ("exists" if "exist" in match.group(3).lower()
                    or "is set" in match.group(3).lower() else "missing")
        return DictCompareTrigger(bot, match.group(1).strip(),
                                  match.group(2), operator)
    match = re.fullmatch(
        r'(?:dict|dictionary)\s+"([^"]+)"\s+key\s+"([^"]+)"\s+'
        r'(is greater than|is less than|is at least|is at most|is not|'
        r'is exactly|is)\s+(.+)', text, re.I)
    if match:
        name, key, phrase, value = (match.group(1).strip(), match.group(2),
                                    match.group(3).lower(),
                                    match.group(4).strip())
        operator = dict(_OPERATORS)[phrase]
        if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
            value = _unescape(value[1:-1])
        return DictCompareTrigger(bot, name, key, operator, value)

    # --- variables ---------------------------------------------------
    match = re.fullmatch(
        r'variable\s+"([^"]+)"\s+(is greater than|is less than|'
        r'is at least|is at most|is not|is exactly|is)\s+(.+)', text, re.I)
    if match:
        name, phrase, value = (match.group(1), match.group(2).lower(),
                               match.group(3).strip())
        operator = dict(_OPERATORS)[phrase]
        if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
            value = _unescape(value[1:-1])
        return VariableCompareTrigger(bot, name, operator, value)

    raise DslError("bad_condition",
                   "I do not understand this condition. Check the code guide.",
                   params={"value": text})


# ---------------------------------------------------------------------------
# Actions
# ---------------------------------------------------------------------------

def _read_reason(cursor: _Cursor) -> str:
    if cursor.accept("because", "for", "reason"):
        return cursor.text("the reason")
    return "Chat chaos"


def _tag(action: Action, block_type: str, **fields: Any) -> Action:
    """Remember the block this DSL action came from.

    Several action factories return closures, so their arguments cannot be
    inspected later.  The block preview ("Block view" / "Use in block editor")
    uses this little annotation to rebuild the matching editor blocks.
    """
    action.dsl_meta = {"type": block_type, "fields": fields}  # type: ignore[attr-defined]
    return action


def _parse_action(text: str, bot: "InteractiveBot",
                  functions: dict[str, UserFunctionAction] | None = None
                  ) -> Action:
    cursor = _Cursor(_tokenise(text))
    first = cursor.word()

    if (first == "call"
            or (first == "run"
                and cursor.peek_word(1) not in ("code", "python"))
            or (first == "do" and cursor.peek_word(1) != "send")):
        return _parse_function_call(text, functions or {}, first)

    if first == "ask" and cursor.peek_word(1) == "ai":
        _require_ai(bot)
        cursor.accept("ask")
        cursor.accept("ai")
        prompt = cursor.text("the prompt")
        save_to = ""
        system = ""
        while not cursor.done():
            if cursor.accept("saving", "save"):
                cursor.accept("result")
                cursor.accept("in", "to")
                save_to = cursor.text("the variable name")
            elif cursor.accept("with", "using"):
                cursor.accept("system")
                system = cursor.text("the system prompt")
            else:
                raise DslError(
                    "unexpected_text",
                    f"Unexpected '{cursor.peek().value}' in the AI action.")
        return AIGenerateAction(bot, prompt, save_to=save_to, system=system)

    if first == "send" and cursor.peek_word(1) == "game":
        cursor.accept("send")
        cursor.accept("game")
        name = cursor.text("the game command name")
        args = ""
        if cursor.accept("with"):
            args = cursor.text("the command arguments")
        cursor.finish()
        return GameCommandAction(name, args)

    if first in ("reply", "respond"):
        cursor.accept(first)
        value = cursor.text("the reply text")
        cursor.finish()
        return _tag(reply(value), "act_reply", TEXT=value)

    if first == "say":
        cursor.accept("say")
        value = cursor.text("the chat message")
        cursor.finish()
        return _tag(send_chat(value), "act_send_chat", TEXT=value)

    if first == "send" and cursor.peek_word(1) != "http":
        cursor.accept("send")
        cursor.accept("chat")
        value = cursor.text("the chat message")
        cursor.finish()
        return _tag(send_chat(value), "act_send_chat", TEXT=value)

    if first == "announce":
        cursor.accept("announce")
        value = cursor.text("the announcement")
        color = "primary"
        if cursor.accept("as", "in"):
            color = cursor.option(COLORS, "the colour")
        cursor.finish()
        return _tag(announce(value, color=color), "act_announce",
                    TEXT=value, COLOR=color)

    if first == "shoutout":
        cursor.accept("shoutout")
        if cursor.accept("sender", "author", "them"):
            value = "{user}"
        else:
            value = cursor.text("the user name")
        cursor.finish()
        return _tag(shoutout(value), "act_shoutout", USER=value)

    if first == "ban":
        cursor.accept("ban")
        cursor.accept("the")
        named = bool(cursor.accept("user", "viewer"))
        if not named and cursor.accept("sender", "author", "them"):
            reason = _read_reason(cursor)
            cursor.finish()
            return _tag(ban_author(reason), "act_ban_author", REASON=reason)
        user = cursor.text("the user name")
        reason = _read_reason(cursor)
        cursor.finish()
        return _tag(ban_user(user, reason), "act_ban_user",
                    USER=user, REASON=reason)

    if first == "timeout":
        cursor.accept("timeout")
        cursor.accept("the")
        target = cursor.accept("sender", "author", "them")
        user = "" if target else cursor.text("the user name")
        cursor.expect("for")
        seconds = cursor.number("duration in seconds")
        reason = _read_reason(cursor)
        cursor.finish()
        if target:
            return _tag(timeout_author(int(seconds), reason),
                        "act_timeout_author", SECONDS=int(seconds),
                        REASON=reason)
        return _tag(timeout_user(user, int(seconds), reason),
                    "act_timeout_user", USER=user, SECONDS=int(seconds),
                    REASON=reason)

    if first == "unban":
        cursor.accept("unban")
        cursor.accept("user")
        user = cursor.text("the user name")
        cursor.finish()
        return _tag(unban_user(user), "act_unban_user", USER=user)

    if first == "delete":
        cursor.accept("delete")
        if cursor.accept("dict", "dictionary"):
            name = cursor.text("the dictionary name")
            cursor.expect("key")
            key = cursor.text("the dictionary key")
            cursor.finish()
            return DictDeleteAction(bot, name, key)
        cursor.accept("their")
        cursor.accept("the")
        cursor.expect("message")
        cursor.finish()
        return _tag(delete_message(), "act_delete_message")

    if first in ("show", "hide"):
        return _parse_show(cursor)

    if first == "play":
        return _parse_play(cursor)

    if first == "clear":
        cursor.accept("clear")
        if cursor.accept("dict", "dictionary", "dicts", "dictionaries"):
            name = ""
            if not cursor.done() and not cursor.accept("all"):
                name = cursor.text("the dictionary name")
            cursor.finish()
            return DictClearAction(bot, name)
        if cursor.accept("overlay", "screen", "text"):
            cursor.finish()
            return ClearOverlayAction()
        if cursor.accept("media", "video", "images"):
            cursor.finish()
            return ClearMediaAction()
        if cursor.accept("canvas", "drawing"):
            cursor.finish()
            return CanvasClearAction()
        raise DslError("bad_action",
                       "Write 'clear overlay' or 'clear media' here.")

    if first == "stop":
        cursor.accept("stop")
        if cursor.accept("media", "video", "sound", "audio", "obs"):
            cursor.finish()
            return StopMediaAction()
        raise DslError("bad_action", "Write 'stop media' or 'stop obs' here.")

    if first == "switch" or (first == "change"
                              and cursor.peek_word(1) not in
                              ("variable", "dict", "dictionary")):
        cursor.accept(first)
        cursor.accept("the")
        cursor.expect("scene")
        cursor.accept("to")
        scene = cursor.text("the scene name")
        cursor.finish()
        return _tag(obs_scene(scene), "act_obs_scene", SCENE=scene)

    if first == "set":
        return _parse_set(cursor, bot)

    if first in ("change", "add", "increase", "decrease"):
        return _parse_change_variable(cursor, bot)

    if first == "speak":
        cursor.accept("speak")
        value = cursor.text("the spoken text")
        voice = ""
        if cursor.accept("with", "in", "using"):
            cursor.accept("voice")
            voice = cursor.text("the voice name")
        cursor.finish()
        return _tag(speak(value, voice=voice), "act_speak",
                    TEXT=value, VOICE=voice)

    if first == "wait":
        cursor.accept("wait")
        seconds = cursor.number("duration in seconds")
        cursor.finish()
        return _tag(wait_action(seconds), "act_wait", SECONDS=seconds)

    if first == "draw":
        if cursor.peek_word(1) in ("giveaway", "raffle"):
            return _parse_game(cursor)
        cursor.accept("draw")
        shape = cursor.accept("pixel", "rect", "line", "text")
        if shape is None:
            raise DslError(
                "bad_action",
                "Write 'draw pixel at X Y', 'draw rect ...', 'draw line ...' "
                "or 'draw text \"...\" at X Y'.")
        text_value = ""
        if shape == "text" and cursor.peek() and cursor.peek().kind == "string":
            text_value = cursor.text("the canvas text")
        cursor.expect("at")
        x = _num_text(cursor.number("the X coordinate"))
        y = _num_text(cursor.number("the Y coordinate"))
        width = height = size = "0"
        color = "#a970ff"
        while not cursor.done():
            if cursor.accept("width"):
                width = _num_text(cursor.number("the width"))
            elif cursor.accept("height"):
                height = _num_text(cursor.number("the height"))
            elif cursor.accept("size"):
                size = _num_text(cursor.number("the size"))
            elif cursor.accept("color", "colour"):
                color = cursor.text("the colour")
            elif cursor.accept("text"):
                text_value = cursor.text("the canvas text")
            else:
                raise DslError(
                    "unexpected_text",
                    f"Unexpected '{cursor.peek().value}' in the draw action.")
        cursor.finish()
        return CanvasDrawAction(shape, color, x=x, y=y, width=width,
                                height=height, size=size, text=text_value)

    if first == "obs":
        cursor.accept("obs")
        if cursor.accept("request"):
            request_name = cursor.text("the OBS request name")
            fields = ""
            if cursor.accept("with", "fields"):
                fields = cursor.text("the JSON fields")
            cursor.finish()
            return ObsRequestAction(request_name, fields)
        if cursor.accept("stop"):
            cursor.finish()
            return StopMediaAction()
        raise DslError("bad_action",
                       "Write 'obs request \"Name\" with \"{...}\"' or "
                       "'stop obs' here.")

    if first in ("run", "python"):
        verb = cursor.accept("run", "python")
        if verb == "run":
            cursor.accept("code", "python")
        value = cursor.text("the Python code")
        cursor.finish()
        try:
            return PythonCodeAction(value)
        except SyntaxError as exc:
            raise DslError(
                "bad_python",
                f"Python syntax error: {exc.msg} (line {exc.lineno}).",
            ) from None

    if first == "log":
        cursor.accept("log")
        value = cursor.text("the log text")
        level = "info"
        if cursor.accept("as"):
            level = cursor.option(tuple(LEVELS), "the log level")
        cursor.finish()
        return _tag(log_message(value, LEVELS[level]), "act_log",
                    TEXT=value, LEVEL=level)

    if first in ("start", "draw", "cancel", "end"):
        return _parse_game(cursor)

    if first in ("send", "do"):
        cursor.accept("do")
        cursor.accept("send")
        cursor.accept("http")
        cursor.accept("request")
        method = cursor.option(("get", "post", "put", "delete"),
                               "the HTTP method").upper()
        url = cursor.text("the URL")
        body = ""
        save_to = ""
        while not cursor.done():
            if cursor.accept("with"):
                cursor.accept("body")
                body = cursor.text("the request body")
            elif cursor.accept("saving", "save"):
                cursor.accept("result")
                cursor.accept("in", "to")
                save_to = cursor.text("the variable name")
            else:
                raise DslError(
                    "unexpected_text",
                    f"Unexpected '{cursor.peek().value}' in this HTTP action.")
        return HttpRequestAction(method, url, body=body, save_to_var=save_to)

    raise DslError("bad_action",
                   "I do not know this action. Check the code guide.",
                   params={"value": text})


_CALL_RE = re.compile(
    r"^(?:call|run|do)\s+([A-Za-z_][A-Za-z0-9_]*)\s*(.*)$", re.I)


def _parse_function_call(text: str,
                         functions: dict[str, UserFunctionAction],
                         verb: str) -> Action:
    match = _CALL_RE.match(text.strip())
    if not match:
        raise DslError("bad_call",
                       "Write 'call name with value, value' here.")
    name = match.group(1)
    rest = match.group(2).strip()
    if rest.lower().startswith("with "):
        rest = rest[5:].strip()
    function = functions.get(name.lower())
    if function is None:
        raise DslError(
            "unknown_function",
            f"There is no function named '{name}'. Define it first with "
            f"'function {name} with ...'.",
            params={"name": name},
        )
    args = split_call_args(rest)
    if len(args) != len(function.params):
        raise DslError(
            "bad_call_args",
            f"'{name}' expects {len(function.params)} argument(s), "
            f"but got {len(args)}.",
            params={"name": name, "expected": len(function.params),
                    "got": len(args)},
        )
    return CallUserFunctionAction(function, args)


def _parse_show(cursor: _Cursor) -> Action:
    verb = cursor.accept("show", "hide")
    assert verb is not None
    what = cursor.accept("text", "alert", "image", "video", "source")

    if what == "source":
        name = cursor.text("the source name")
        scene = ""
        if cursor.accept("in", "on"):
            cursor.accept("scene")
            scene = cursor.text("the scene name")
        cursor.finish()
        return _tag(set_source_visibility(name, verb == "show",
                                          scene=scene or None),
                    "act_obs_source", STATE=verb, SOURCE=name,
                    SCENE=scene or "")

    if what == "text":
        value = cursor.text("the text")
        duration = 4.0
        position = "bottom"
        style = "caption"
        while not cursor.done():
            if cursor.accept("for"):
                duration = cursor.number("duration in seconds")
            elif cursor.accept("at", "in"):
                position = cursor.option(POSITIONS, "the position")
            elif cursor.accept("as", "in"):
                style = cursor.option(STYLES, "the style")
            else:
                raise DslError("unexpected_text",
                               f"Unexpected '{cursor.peek().value}' here.")
        return _tag(show_text(value, duration=duration, position=position,
                              style=style),
                    "act_show_text", TEXT=value, DURATION=duration,
                    POSITION=position, STYLE=style)

    if what == "alert":
        value = cursor.text("the alert text")
        duration = 3.0
        title = ""
        while not cursor.done():
            if cursor.accept("for"):
                duration = cursor.number("duration in seconds")
            elif cursor.accept("titled", "as", "with"):
                title = cursor.text("the alert title")
            else:
                raise DslError("unexpected_text",
                               f"Unexpected '{cursor.peek().value}' here.")
        return _tag(show_alert(value, duration=duration, title=title),
                    "act_show_alert", TEXT=value, DURATION=duration,
                    TITLE=title)

    if what == "image":
        value = cursor.text("the image file or URL")
        duration = 5.0
        position = "center"
        size = "contain"
        while not cursor.done():
            if cursor.accept("for"):
                duration = cursor.number("duration in seconds")
            elif cursor.accept("at", "in"):
                position = cursor.option(POSITIONS, "the position")
            elif cursor.accept("fit", "as"):
                size = cursor.option(("contain", "cover"), "the fit mode")
            else:
                raise DslError("unexpected_text",
                               f"Unexpected '{cursor.peek().value}' here.")
        return _tag(show_image(value, duration=duration, position=position,
                               size=size),
                    "act_show_image", PATH=value, DURATION=duration,
                    POSITION=position, SIZE=size)

    if what == "video":
        value = cursor.text("the video file or URL")
        duration = 0.0
        position = "center"
        volume: float | None = None
        while not cursor.done():
            if cursor.accept("for"):
                duration = cursor.number("duration in seconds")
            elif cursor.accept("at", "in"):
                position = cursor.option(POSITIONS, "the position")
            elif cursor.accept("volume"):
                volume = max(0.0, min(1.0, cursor.number("volume") / 100.0))
            else:
                raise DslError("unexpected_text",
                               f"Unexpected '{cursor.peek().value}' here.")
        return _tag(show_video(value, duration=duration, position=position,
                               volume=volume),
                    "act_show_video", PATH=value, DURATION=duration,
                    POSITION=position,
                    VOLUME=(80 if volume is None else volume * 100))

    raise DslError("bad_action",
                   "Write 'show text', 'show alert', 'show image', "
                   "'show video', 'show source' or 'hide source' here.")


def _parse_play(cursor: _Cursor) -> Action:
    cursor.accept("play")
    kind = cursor.accept("media", "video", "sound", "audio", "image")
    if kind is None:
        raise DslError(
            "bad_action",
            "Write 'play media \"file\"' or 'play sound \"file\"' here.")
    value = cursor.text("the file name or URL")
    source = "auto"
    volume: float | None = None
    duration = 0.0
    position = "center"
    title = ""
    while not cursor.done():
        if cursor.accept("source", "in"):
            source = cursor.option(SOURCES, "the media source")
        elif cursor.accept("volume"):
            volume = max(0.0, min(1.0, cursor.number("volume") / 100.0))
        elif cursor.accept("for"):
            duration = cursor.number("duration in seconds")
        elif cursor.accept("at"):
            position = cursor.option(POSITIONS, "the position")
        elif cursor.accept("titled", "title"):
            title = cursor.text("the title")
        else:
            raise DslError("unexpected_text",
                           f"Unexpected '{cursor.peek().value}' here.")
    if kind in ("sound", "audio"):
        kind = "audio"
    return _tag(play_media(value, kind=kind, source=source, volume=volume,
                           duration=duration, position=position, title=title),
                "act_play_media", PATH=value, SOURCE=source,
                VOLUME=(80 if volume is None else volume * 100),
                DURATION=duration, POSITION=position, TITLE=title)


def _parse_set(cursor: _Cursor, bot: "InteractiveBot") -> Action:
    cursor.accept("set")
    if cursor.accept("default"):
        cursor.accept("in")
        if not cursor.accept("dict", "dictionary"):
            raise DslError("bad_action",
                           "Write 'set default in dict \"name\" key \"key\" "
                           "to value' here.")
        name = cursor.text("the dictionary name")
        cursor.expect("key")
        key = cursor.text("the dictionary key")
        cursor.expect("to")
        value = cursor.literal("the default value")
        cursor.finish()
        return DictSetAction(bot, name, key, value, default_only=True)
    if cursor.accept("dict", "dictionary"):
        name = cursor.text("the dictionary name")
        cursor.expect("key")
        key = cursor.text("the dictionary key")
        cursor.expect("to")
        value = cursor.literal("the value")
        cursor.finish()
        return DictSetAction(bot, name, key, value)
    if cursor.accept("text", "caption"):
        value = cursor.text("the text")
        source = ""
        if cursor.accept("on", "in"):
            cursor.accept("source")
            source = cursor.text("the OBS source name")
        cursor.finish()
        return _tag(set_obs_text(value, source=source or None),
                    "act_obs_text", SOURCE=source or "", TEXT=value)
    if cursor.accept("variable"):
        name = cursor.text("the variable name")
        cursor.expect("to")
        if cursor.accept("random", "rand"):
            cursor.accept("between")
            low = cursor.literal("the minimum value")
            cursor.accept("and")
            high = cursor.literal("the maximum value")
            cursor.finish()
            for value in (low, high):
                if "{" in value:
                    continue  # a variable or dict placeholder, rendered later
                try:
                    float(value)
                except ValueError:
                    raise DslError(
                        "bad_number",
                        "Write two numbers after 'random', for example "
                        "'set variable roll to random 1 6'.",
                        params={"value": value},
                    ) from None
            return RandomVariableAction(bot, name, low, high)
        value = cursor.literal("the value")
        cursor.finish()
        return SetVariableAction(bot, name, value)
    raise DslError("bad_action",
                   "Write 'set text ...' or 'set variable ...' here.")


def _parse_change_variable(cursor: _Cursor, bot: "InteractiveBot") -> Action:
    verb = cursor.accept("change", "add", "increase", "decrease")
    assert verb is not None
    cursor.accept("to")
    if cursor.accept("dict", "dictionary"):
        name = cursor.text("the dictionary name")
        cursor.expect("key")
        key = cursor.text("the dictionary key")
        cursor.accept("to", "by")
        amount = cursor.literal("the amount")
        cursor.finish()
        if verb == "decrease" and not amount.startswith("-"):
            amount = "-" + amount
        return DictChangeAction(bot, name, key, amount)
    cursor.expect("variable")
    name = cursor.text("the variable name")
    cursor.accept("to", "by")
    # The amount may be a bare number ("by 1") or quoted ("by \"-2\"").
    amount = cursor.literal("the amount")
    cursor.finish()
    try:
        numeric = float(amount)
    except ValueError:
        raise DslError("bad_number",
                       "Write a number to add or subtract.",
                       params={"value": amount}) from None
    if verb == "decrease":
        numeric = -numeric
    return ChangeVariableAction(bot, name, str(numeric))


def _parse_game(cursor: _Cursor) -> Action:
    verb = cursor.accept("start", "draw", "cancel", "end")
    if verb == "start":
        if cursor.accept("giveaway", "raffle"):
            duration: Any = "120"
            keyword = "join"
            winners: Any = "1"

            def game_value(what: str) -> str:
                token = cursor.peek()
                if token is None:
                    raise DslError("bad_number", f"Expected a {what} here.")
                if token.kind == "number":
                    return _num_text(cursor.number(what))
                if token.kind in ("word", "string") and "{" in token.value:
                    return cursor.literal(what)
                raise DslError("bad_number", f"Expected a {what} here.")

            while not cursor.done():
                if cursor.accept("for"):
                    duration = game_value("duration in seconds")
                    cursor.accept("seconds", "second", "s")
                elif cursor.accept("keyword"):
                    keyword = cursor.text("the entry keyword")
                elif cursor.accept("with"):
                    token = cursor.peek()
                    next_word = cursor.peek_word(1)
                    is_count = bool(token and token.kind == "number") or bool(
                        token and token.kind in ("word", "string")
                        and "{" in token.value
                        and next_word in ("winner", "winners")
                    )
                    if is_count:
                        winners = game_value("winner count")
                        cursor.accept("winner", "winners")
                    else:
                        keyword = cursor.text("the entry keyword")
                elif cursor.accept("winners"):
                    winners = game_value("winner count")
                else:
                    raise DslError("unexpected_text",
                                   f"Unexpected '{cursor.peek().value}' here.")
            return StartRaffleAction(duration, keyword, winners)
        if cursor.accept("poll"):
            question = cursor.text("the poll question")
            options: list[str] = []
            if cursor.accept("with", "options"):
                while cursor.peek() and cursor.peek().kind == "string":
                    options.append(cursor.text("an option"))
                    if cursor.peek() and cursor.peek().kind == "symbol":
                        cursor.index += 1
                    cursor.accept("or", "and")
            duration = 120.0
            if cursor.accept("for"):
                duration = cursor.number("duration in seconds")
            cursor.finish()
            if len(options) < 2:
                raise DslError("bad_options",
                               "A poll needs at least two options in quotes.")
            return StartPollAction(question, options[:8], duration)
        raise DslError("bad_action",
                       "Write 'start giveaway' or 'start poll' here.")
    if cursor.accept("giveaway", "raffle"):
        cursor.finish()
        return DrawRaffleAction() if verb == "draw" else CancelRaffleAction()
    if cursor.accept("poll"):
        cursor.finish()
        return EndPollAction()
    raise DslError("bad_action", "Write 'draw giveaway' or 'end poll' here.")


# ---------------------------------------------------------------------------
# Rule / block parsing
# ---------------------------------------------------------------------------

_HEADER = re.compile(r"^(when|every|first|randomly|random|chance)\b", re.I)
_COOLDOWN = re.compile(
    r"\s+at\s+most\s+once\s+every\s+(" + NUMBER + r")\s+seconds?$", re.I)
_PER_USER = re.compile(
    r"\s+once\s+per\s+user\s+every\s+(" + NUMBER + r")\s+seconds?$", re.I)
_ONCE = re.compile(r"\s+only\s+once$", re.I)


def _prepare(source: str) -> list[_Line]:
    lines: list[_Line] = []
    for number, raw in enumerate(_normalise(source or "").splitlines(),
                                 start=1):
        raw = raw.replace("\t", "    ").rstrip()
        stripped = _strip_comment(raw).rstrip()
        if not stripped.strip():
            continue
        indent = len(stripped) - len(stripped.lstrip(" "))
        lines.append(_Line(number, indent, stripped.strip()))
    return lines


def _next_indent(lines: list[_Line], start: int, parent: int) -> int | None:
    if start < len(lines) and lines[start].indent > parent:
        return lines[start].indent
    return None


def _compile_block(lines: list[_Line], start: int, indent: int,
                   bot: "InteractiveBot", program: CompiledProgram,
                   functions: dict[str, UserFunctionAction] | None = None
                   ) -> tuple[Action | None, int]:
    functions = functions or {}
    actions: list[Action] = []
    index = start
    while index < len(lines):
        entry = lines[index]
        if entry.indent < indent:
            break
        if entry.indent > indent:
            program.issues.append(Issue(
                "error", "dsl_indent",
                message="This line is indented too far.",
                line=entry.number))
            index += 1
            continue
        lower = entry.text.lower()
        if lower == "else:":
            break
        if lower.startswith("repeat "):
            match = re.fullmatch(rf"repeat\s+({NUMBER})\s+times?\s*:", lower)
            if not match:
                program.issues.append(Issue(
                    "error", "dsl_bad_block",
                    message="Write 'repeat 3 times:' here.",
                    line=entry.number))
                index += 1
                continue
            times = _int_value(match.group(1), "repeat count")
            child_indent = _next_indent(lines, index + 1, indent)
            if child_indent is None:
                program.issues.append(Issue(
                    "error", "dsl_empty_block",
                    message="The repeat block has no actions inside it.",
                    line=entry.number))
                index += 1
                continue
            inner, index = _compile_block(
                lines, index + 1, child_indent, bot, program, functions)
            if inner is None:
                program.issues.append(Issue(
                    "error", "dsl_empty_block",
                    message="The repeat block has no actions inside it.",
                    line=entry.number))
                continue
            actions.append(RepeatAction(times, inner))
            continue
        if lower in ("random branch:", "chance:", "weighted random:"):
            branch_indent = _next_indent(lines, index + 1, indent)
            if branch_indent is None:
                program.issues.append(Issue(
                    "error", "dsl_empty_block",
                    message="The random branch block has no branches.",
                    line=entry.number))
                index += 1
                continue
            branches: list[tuple[float, Action | None]] = []
            index += 1
            while index < len(lines) and lines[index].indent == branch_indent:
                branch = lines[index]
                match = re.fullmatch(
                    r"(\d+(?:[.,]\d+)?)\s*%\s*:", branch.text)
                if not match:
                    program.issues.append(Issue(
                        "error", "dsl_bad_block",
                        message="Write a branch as '70%:' here.",
                        line=branch.number))
                    index += 1
                    continue
                weight = float(match.group(1).replace(",", "."))
                action_indent = _next_indent(lines, index + 1, branch_indent)
                if action_indent is None:
                    program.issues.append(Issue(
                        "error", "dsl_empty_block",
                        message="This random branch has no actions.",
                        line=branch.number))
                    index += 1
                    continue
                inner, index = _compile_block(
                    lines, index + 1, action_indent, bot, program, functions)
                if inner is None:
                    program.issues.append(Issue(
                        "error", "dsl_empty_block",
                        message="This random branch has no actions.",
                        line=branch.number))
                    continue
                branches.append((weight, inner))
            if len(branches) < 2:
                program.issues.append(Issue(
                    "error", "dsl_bad_block",
                    message="A random branch block needs at least two "
                            "branches, for example '70%:' and '30%:'.",
                    line=entry.number))
                continue
            actions.append(RandomBranchAction(branches=branches))
            continue
        if lower.startswith("if "):
            condition_text = entry.text[3:].strip()
            if condition_text.endswith(":"):
                condition_text = condition_text[:-1].rstrip()
            try:
                trigger = _parse_condition(condition_text, bot)
            except DslError as exc:
                program.issues.append(Issue(
                    "error", "dsl_" + exc.code, message=str(exc),
                    line=entry.number, params=exc.params))
                index += 1
                continue
            child_indent = _next_indent(lines, index + 1, indent)
            if child_indent is None:
                program.issues.append(Issue(
                    "error", "dsl_empty_block",
                    message="The if block has no actions inside it.",
                    line=entry.number))
                index += 1
                continue
            then_action, index = _compile_block(
                lines, index + 1, child_indent, bot, program, functions)
            else_action = None
            saw_else = (index < len(lines)
                        and lines[index].indent == indent
                        and lines[index].text.lower() == "else:")
            if saw_else:
                index += 1
                else_indent = _next_indent(lines, index, indent)
                if else_indent is None:
                    program.issues.append(Issue(
                        "error", "dsl_empty_block",
                        message="The else block has no actions inside it.",
                        line=entry.number))
                else:
                    else_action, index = _compile_block(
                        lines, index, else_indent, bot, program, functions)
            if then_action is None and else_action is None:
                program.issues.append(Issue(
                    "error", "dsl_empty_block",
                    message="The if block has no actions inside it.",
                    line=entry.number))
                continue
            actions.append(ConditionalAction(trigger, then_action,
                                             else_action))
            continue
        if entry.text.endswith(":"):
            program.issues.append(Issue(
                "error", "dsl_bad_block",
                message="I do not know this block. Use 'repeat N times:' "
                "or 'if ...:'.",
                line=entry.number))
            index += 1
            continue
        try:
            action = _parse_action(entry.text, bot, functions)
        except DslError as exc:
            program.issues.append(Issue(
                "error", "dsl_" + exc.code, message=str(exc),
                line=entry.number, params=exc.params))
            index += 1
            continue
        actions.append(action)
        index += 1

    if not actions:
        return None, index
    if len(actions) == 1:
        return actions[0], index
    return SequenceAction(*actions), index


def _parse_header(text: str, bot: "InteractiveBot") -> tuple[Trigger, str]:
    original = text.strip()
    modifiers: list[tuple[str, float]] = []
    value = original
    while True:
        match = _PER_USER.search(value)
        if match:
            modifiers.append(("per_user", _number_value(match.group(1))))
            value = value[:match.start()].rstrip()
            continue
        match = _COOLDOWN.search(value)
        if match:
            modifiers.append(("global", _number_value(match.group(1))))
            value = value[:match.start()].rstrip()
            continue
        match = _ONCE.search(value)
        if match:
            modifiers.append(("once", 0.0))
            value = value[:match.start()].rstrip()
            continue
        break

    lower = value.lower()
    if lower.startswith("when "):
        trigger = _parse_condition(value[5:], bot)
    elif _HEADER.match(value):
        trigger = _parse_condition(value, bot)
    else:
        raise DslError("bad_rule",
                       "A rule starts with 'when', 'every', 'first message' "
                       "or 'randomly'.")

    for kind, seconds in modifiers:
        if kind == "once":
            trigger = OnceTrigger(trigger)
        elif seconds <= 0:
            raise DslError("bad_number", "Cooldown must be positive.")
        else:
            trigger = CooldownTrigger(trigger, seconds,
                                      global_cooldown=(kind == "global"))
    return trigger, original


def _count_actions(action: Action) -> int:
    if isinstance(action, SequenceAction):
        return sum(_count_actions(item) for item in action.actions)
    return 1


_FUNCTION_RE = re.compile(
    r"^function\s+([A-Za-z_][A-Za-z0-9_]*)\s*"
    r"(?:with\s+(.+)|(?:\((.*)\)))?\s*$", re.I | re.S)


def _parse_function_header(text: str) -> tuple[str, list[str]]:
    match = _FUNCTION_RE.match(text.strip())
    if not match:
        raise DslError(
            "bad_function",
            "Write 'function name with parameter, parameter' here.")
    name = match.group(1)
    raw = (match.group(2) if match.group(2) is not None
           else match.group(3) or "").strip()
    params = split_call_args(raw)
    clean: list[str] = []
    for param in params:
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", param):
            raise DslError(
                "bad_parameter",
                f"'{param}' is not a valid parameter name.",
                params={"value": param})
        if param.lower() in {item.lower() for item in clean}:
            raise DslError(
                "duplicate_parameter",
                f"The parameter '{param}' is listed twice.",
                params={"value": param})
        clean.append(param)
    return name, clean


def compile_dsl(bot: "InteractiveBot", source: str) -> CompiledProgram:
    """Compile the simple rule language into the same ``Rule`` objects."""
    program = CompiledProgram()
    lines = _prepare(source)
    used_names: set[str] = set()
    functions: dict[str, UserFunctionAction] = {}
    consumed: set[int] = set()
    headers: dict[int, tuple[str, list[str], int, int, int]] = {}

    # Pass 1: collect every function header, so rules (and other functions)
    # may call functions that are defined further down in the file.
    index = 0
    while index < len(lines):
        entry = lines[index]
        if entry.indent == 0 and entry.text.lower().startswith("function "):
            body_end = index + 1
            while body_end < len(lines) and lines[body_end].indent > 0:
                body_end += 1
            consumed.update(range(index, body_end))
            try:
                name, params = _parse_function_header(entry.text)
            except DslError as exc:
                program.issues.append(Issue(
                    "error", "dsl_" + exc.code, message=str(exc),
                    line=entry.number, params=exc.params,
                    block_id=f"dsl-line-{entry.number}"))
                index = body_end
                continue
            if name.lower() in headers:
                program.issues.append(Issue(
                    "error", "dsl_duplicate_function",
                    message=f"A function named '{name}' already exists.",
                    line=entry.number, block_id=f"dsl-line-{entry.number}"))
                index = body_end
                continue
            body_indent = _next_indent(lines, index + 1, 0)
            if body_indent is None:
                program.issues.append(Issue(
                    "error", "dsl_empty_function",
                    message="Add at least one indented action to this function.",
                    line=entry.number, block_id=f"dsl-line-{entry.number}"))
                index = body_end
                continue
            headers[index] = (name, params, index + 1, body_indent,
                              entry.number)
            index = body_end
            continue
        index += 1

    # Pass 2: compile the bodies.  All headers exist now, so calls can resolve.
    for start, (name, params, body_start, body_indent, line_no) in headers.items():
        action, _ = _compile_block(
            lines, body_start, body_indent, bot, program, functions)
        if action is None:
            program.issues.append(Issue(
                "error", "dsl_empty_function",
                message="Add at least one indented action to this function.",
                line=line_no, block_id=f"dsl-line-{line_no}"))
            continue
        functions[name.lower()] = UserFunctionAction(name, params, action)

    # Pass 3: rules.
    index = 0
    rule_number = 0
    while index < len(lines):
        if index in consumed:
            index += 1
            continue
        entry = lines[index]
        if entry.indent > 0:
            program.issues.append(Issue(
                "error", "dsl_unexpected_indent",
                message="This line does not belong to a rule.",
                line=entry.number))
            index += 1
            continue
        try:
            trigger, header = _parse_header(entry.text, bot)
        except DslError as exc:
            program.issues.append(Issue(
                "error", "dsl_" + exc.code, message=str(exc),
                line=entry.number, params=exc.params,
                block_id=f"dsl-line-{entry.number}"))
            index += 1
            continue

        body_indent = _next_indent(lines, index + 1, 0)
        if body_indent is None:
            program.issues.append(Issue(
                "error", "dsl_no_actions",
                message="Add at least one indented action under this rule.",
                line=entry.number, block_id=f"dsl-line-{entry.number}"))
            index += 1
            continue
        action, next_index = _compile_block(
            lines, index + 1, body_indent, bot, program, functions)
        if action is None:
            program.issues.append(Issue(
                "error", "dsl_no_actions",
                message="Add at least one indented action under this rule.",
                line=entry.number, block_id=f"dsl-line-{entry.number}"))
        else:
            rule_number += 1
            name = _rule_name(header, rule_number)
            base = name
            suffix = 2
            while name in used_names:
                name = f"{base} ({suffix})"
                suffix += 1
            used_names.add(name)
            program.rules.append(Rule(
                trigger=trigger, action=action, name=name,
                metadata={"block_id": f"dsl-line-{entry.number}",
                          "source": "studio-dsl", "line": entry.number},
            ))
            program.rule_summaries.append({
                "id": f"dsl-line-{entry.number}", "name": name,
                "line": entry.number, "actions": _count_actions(action),
            })
        index = next_index

    program.functions = list(functions.values())
    return program

def _rule_name(header: str, number: int) -> str:
    name = re.sub(r"^when\s+", "", header, flags=re.I).strip()
    # The prefix is applied by the trigger, not written by the user.  Keep
    # dashboard labels and block previews free of "!" and "{prefix}".
    name = name.replace("{prefix}", "")
    name = re.sub(r'(command\s+")!+', r'\1', name, flags=re.I)
    # Dashboard labels read more naturally without the quote marks around the
    # command name: "command dance", not 'command "dance"'.
    name = re.sub(r'command\s+"([^"]*)"', r"command \1", name, flags=re.I)
    if len(name) > 58:
        name = name[:55].rstrip() + "..."
    return name or f"Rule {number}"


# ---------------------------------------------------------------------------
# Starter source and examples
# ---------------------------------------------------------------------------

STARTER_CODE = """\
# Welcome new chatters
when message contains "hello"
    reply "Hello {name}! Welcome to the stream."

# Every 100th message
every 100 messages
    show text "Message {count} from {name}!" for 3 seconds at top as caption
"""

EXAMPLES = {
    "starter": STARTER_CODE,
    "command": """\
# Dance command with a cooldown
when command "dance" at most once every 10 seconds
    play media "dance.mp4"
    show alert "Dance time!" for 3 seconds titled "HYPE"
""",
    "moderation": """\
# Delete very long messages from the same viewer
when message is longer than 400 once per user every 30 seconds
    delete message
    timeout sender for 300 seconds because "Long spam"

# Ban the 1000th message, once
when message number 1000 only once
    show alert "{name} sent message 1000" titled "BAN HAMMER"
    ban sender because "Sent the 1000th message"
""",
    "giveaway": """\
# Start a giveaway from chat: giveaway 120 2
when command "giveaway" for admins
    start giveaway for {arg1} seconds keyword "join" with {arg2} winners
    announce "Giveaway started! Type join to enter." as green

# Draw when the admin asks
when command "drawwinner" for admins
    draw giveaway
""",
    "poll": """\
# Quick poll
when command "poll" for admins
    start poll "What should we play?" with "Minecraft", "Valorant", "Just Chatting" for 90 seconds
    announce "Cast your vote in chat!" as blue
""",
    "first": """\
# Greet each viewer once
when first message
    reply "Welcome {name}! Glad you are here."

# Chance-based reward
when randomly 5%
    say "Lucky message from {name}!"
""",
    "blocks": """\
# Repeat and if blocks
when command "roll" for admins
    repeat 3 times:
        show text "Rolling..." for 1 second at center
        wait 1 second
    if randomly 50%:
        say "A natural 20!"
    else:
        say "Just a normal roll."
""",
    "http": """\
# Ask an API and save its answer in a variable
when command "fact" for admins
    send http get "https://catfact.ninja/fact" saving result in "fact"
    say "Fact: {fact}"
""",
    "functions": """\
# Reusable function: greet a viewer by name
function welcome with text, who
    reply "{text}, {who}!"

when command "hello"
    call welcome with "Hello", "{name}"

when first message
    call welcome with "Welcome aboard", "{name}"
""",
}

# The shared preset catalogue (itc.studio.presets) also drives the visual
# editor.  Re-using its sources here keeps the two lists in sync.
from .presets import PRESETS as _PRESETS  # noqa: E402

for _preset in _PRESETS:
    EXAMPLES.setdefault(_preset["id"], _preset["source"])
