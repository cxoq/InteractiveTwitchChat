"""Compile a Blockly workspace into runnable rules.

The editor is deliberately declarative: every block maps either to a trigger
(``when``) or an action (``do``).  Compilation is side-effect free and returns
structured issues so the UI can point at the offending block.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Iterable

from ..actions import (
    Action,
    SequenceAction,
    announce,
    ban_author,
    ban_user,
    delete_message,
    log_message,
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
    obs_scene as obs_scene_action,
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
from .extras import (
    AIGenerateAction,
    AIJudgeTrigger,
    AlwaysTrigger,
    CallUserFunctionAction,
    CanvasClearAction,
    CanvasDrawAction,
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
    SaidWordTrigger,
    SentimentTrigger,
    LengthTrigger,
    ObsRequestAction,
    PythonCodeAction,
    RandomBranchAction,
    RandomVariableAction,
    RepeatAction,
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

LEVELS = {"info": logging.INFO, "warning": logging.WARNING,
          "error": logging.ERROR, "debug": logging.DEBUG}


@dataclass
class Issue:
    level: str          # "error" | "warning"
    code: str
    block_id: str = ""
    message: str = ""
    params: dict[str, Any] = field(default_factory=dict)
    line: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "level": self.level,
            "code": self.code,
            "blockId": self.block_id,
            "message": self.message,
            "params": self.params,
            "line": self.line,
        }


@dataclass
class CompiledProgram:
    rules: list[Rule] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    rule_summaries: list[dict[str, Any]] = field(default_factory=list)
    # User functions declared in the DSL (used by the block preview).
    functions: list[Any] = field(default_factory=list)

    @property
    def has_errors(self) -> bool:
        return any(issue.level == "error" for issue in self.issues)

    @property
    def errors(self) -> list[Issue]:
        return [i for i in self.issues if i.level == "error"]

    def to_dict(self) -> dict[str, Any]:
        return {
            "ruleCount": len(self.rules),
            "issues": [i.to_dict() for i in self.issues],
            "rules": self.rule_summaries,
            "ok": not self.has_errors,
        }


class BlockError(Exception):
    def __init__(self, code: str, message: str, block: dict[str, Any] | None = None,
                 params: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.block_id = (block or {}).get("id", "")
        self.params = params or {}


def _inputs(block: dict[str, Any]) -> dict[str, Any]:
    return block.get("inputs") or {}


def _fields(block: dict[str, Any]) -> dict[str, Any]:
    return block.get("fields") or {}


def _nested(block: dict[str, Any], name: str) -> dict[str, Any] | None:
    value = _inputs(block).get(name) or {}
    child = value.get("block") or value.get("shadow")
    return child if isinstance(child, dict) else None


def _text(block: dict[str, Any], name: str, default: str = "") -> str:
    value = _fields(block).get(name, default)
    return str(value) if value is not None else ""


def _number(block: dict[str, Any], name: str, default: float = 0.0) -> float:
    raw = _text(block, name, str(default)).strip().replace(",", ".")
    try:
        return float(raw)
    except ValueError:
        raise BlockError("bad_number", f"'{raw}' is not a number.", block,
                         {"field": name, "value": raw}) from None


def _choice(block: dict[str, Any], name: str, default: str) -> str:
    return _text(block, name, default).strip() or default


def _check(block: dict[str, Any], name: str) -> bool:
    return _text(block, name, "FALSE").upper() == "TRUE"


def _required_text(block: dict[str, Any], name: str, label: str) -> str:
    value = _text(block, name).strip()
    if not value:
        raise BlockError("missing_field", f"{label} cannot be empty.", block,
                         {"field": name})
    return value


class ProgramCompiler:
    """Turn a Blockly workspace dict into rules for one bot instance."""

    def __init__(self, bot: "InteractiveBot") -> None:
        self.bot = bot
        self.program = CompiledProgram()
        self.functions: dict[str, UserFunctionAction] = {}

    # ------------------------------------------------------------------
    def compile(self, workspace: dict[str, Any] | None) -> CompiledProgram:
        self.program = CompiledProgram()
        self.functions = {}
        workspace = _normalise_workspace(workspace)
        blocks_root = (workspace.get("blocks") or {})
        top_blocks = blocks_root.get("blocks") or []
        if not isinstance(top_blocks, list):
            top_blocks = []

        self._collect_functions(top_blocks)

        used_names: set[str] = set()
        for index, block in enumerate(top_blocks, start=1):
            if not isinstance(block, dict):
                continue
            if block.get("type") == "itc_function":
                continue
            if block.get("type") != "itc_rule":
                self._issue(
                    "warning", "top_level_block", block,
                    "Only rule and function blocks can sit on the workspace "
                    "background.",
                )
                continue
            try:
                rule = self._compile_rule(block, index, used_names)
            except BlockError as exc:
                self._issue("error", exc.code, block, str(exc), exc.params)
                continue
            if rule is not None:
                self.program.rules.append(rule)
                self.program.rule_summaries.append({
                    "id": block.get("id", ""),
                    "name": rule.name,
                    "actions": self._count_actions(rule.action),
                })

        return self.program

    # ------------------------------------------------------------------
    def _collect_functions(self, top_blocks: list[Any]) -> None:
        """Register function signatures first, then compile their bodies.

        Two passes let a function call another one that sits later on the
        workspace, mirroring the simple-language compiler.
        """
        pending: list[tuple[dict[str, Any], UserFunctionAction]] = []
        seen: set[str] = set()
        for block in top_blocks:
            if not isinstance(block, dict) or block.get("type") != "itc_function":
                continue
            try:
                raw_name = _required_text(block, "NAME", "Function name").strip()
                if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", raw_name):
                    raise BlockError(
                        "bad_function_name",
                        "Function names may only use letters, numbers and _.",
                        block)
                key = raw_name.lower()
                if key in seen:
                    raise BlockError(
                        "duplicate_function",
                        f"A function named '{raw_name}' already exists.", block)
                params = split_call_args(_text(block, "PARAMS"))
                clean: list[str] = []
                for param in params:
                    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", param):
                        raise BlockError(
                            "bad_parameter",
                            f"'{param}' is not a valid parameter name.", block)
                    if param.lower() in {item.lower() for item in clean}:
                        raise BlockError(
                            "duplicate_parameter",
                            f"The parameter '{param}' is listed twice.", block)
                    clean.append(param)
            except BlockError as exc:
                self._issue("error", exc.code, block, str(exc), exc.params)
                continue
            seen.add(key)
            function = UserFunctionAction(raw_name, clean, None)
            self.functions[key] = function
            pending.append((block, function))

        for block, function in pending:
            body_block = _nested(block, "DO")
            if body_block is None:
                self._issue("error", "empty_function", block,
                            "Add at least one action to this function.")
                continue
            try:
                function.body = self._compile_statements(body_block)
            except BlockError as exc:
                self._issue("error", exc.code, block, str(exc), exc.params)
                continue
            if function.body is None:
                self._issue("error", "empty_function", block,
                            "Add at least one action to this function.")

    # ------------------------------------------------------------------
    def _compile_rule(self, block: dict[str, Any], index: int,
                      used_names: set[str]) -> Rule | None:
        raw_name = _text(block, "NAME").strip()
        name = raw_name or f"Rule {index}"
        if name in used_names:
            suffix = 2
            while f"{name} ({suffix})" in used_names:
                suffix += 1
            name = f"{name} ({suffix})"
        used_names.add(name)

        condition_block = _nested(block, "CONDITION")
        if condition_block is None:
            self._issue(
                "warning", "no_condition", block,
                "This rule has no condition, so it runs for every message.",
            )
            trigger: Trigger = AlwaysTrigger()
        else:
            trigger = self._compile_condition(condition_block)

        action_block = _nested(block, "DO")
        if action_block is None:
            raise BlockError("no_actions",
                             "Add at least one action to the 'do' slot.", block)
        action = self._compile_statements(action_block)
        if action is None:
            raise BlockError("no_actions",
                             "Add at least one action to the 'do' slot.", block)

        return Rule(trigger=trigger, action=action, name=name,
                    metadata={"block_id": block.get("id", ""),
                              "source": "studio"})

    def _position(self, block: dict[str, Any], default: str = "center") -> str:
        position = _choice(block, "POSITION", default)
        if position == "custom":
            x = _text(block, "X", "50").strip() or "50"
            y = _text(block, "Y", "50").strip() or "50"
            return f"custom:{x},{y}"
        return position

    def _require_ai(self, block: dict[str, Any]) -> None:
        """Reject AI blocks unless a provider is enabled and approved."""
        if not getattr(self.bot, "ai_enabled", False):
            raise BlockError(
                "ai_not_configured",
                "No existing AI: connect and approve an AI provider in "
                "Settings before using this block.",
                block,
            )

    # ------------------------------------------------------------------
    # Conditions
    # ------------------------------------------------------------------
    def _compile_condition(self, block: dict[str, Any] | None) -> Trigger:
        if block is None:
            raise BlockError("missing_condition", "Choose a condition.")
        block_type = str(block.get("type", ""))

        if block_type == "cond_always":
            return AlwaysTrigger()
        if block_type == "cond_contains":
            return self._compile_contains(block)
        if block_type == "cond_from_user":
            users = _split_list(_required_text(block, "USERS", "User list"))
            if not users:
                raise BlockError("missing_field", "Add at least one user.", block)
            return UserTrigger(users)
        if block_type == "cond_role":
            return RoleTrigger([_choice(block, "ROLE", "moderator")])
        if block_type == "cond_nth":
            count = int(_number(block, "N", 1000))
            if count < 1:
                raise BlockError("bad_number", "Message number must be at least 1.",
                                 block)
            if _choice(block, "MODE", "exactly") == "every":
                return EveryNthMessage(count)
            return NthMessage(count)
        if block_type == "cond_random":
            percent = _number(block, "PERCENT", 5)
            if not 0 <= percent <= 100:
                raise BlockError("bad_number",
                                 "Chance must be between 0 and 100.", block)
            return RandomChanceTrigger(percent / 100.0)
        if block_type == "cond_burst":
            count = int(_number(block, "COUNT", 10))
            seconds = _number(block, "SECONDS", 5)
            if count < 1 or seconds <= 0:
                raise BlockError("bad_number",
                                 "Burst needs a positive count and duration.", block)
            return BurstTrigger(count, seconds)
        if block_type == "cond_cooldown":
            inner_block = _nested(block, "INNER")
            if inner_block is None:
                raise BlockError("missing_condition",
                                 "Put a condition inside the cooldown.", block)
            seconds = _number(block, "SECONDS", 10)
            if seconds <= 0:
                raise BlockError("bad_number", "Cooldown must be positive.", block)
            return CooldownTrigger(
                self._compile_condition(inner_block), seconds,
                global_cooldown=not _check(block, "PER_USER"),
            )
        if block_type == "cond_once":
            inner_block = _nested(block, "INNER")
            if inner_block is None:
                raise BlockError("missing_condition",
                                 "Put a condition inside 'only once'.", block)
            return OnceTrigger(self._compile_condition(inner_block))
        if block_type == "cond_and":
            return AllTrigger(
                self._compile_condition(_require_child(block, "A", "first condition")),
                self._compile_condition(_require_child(block, "B", "second condition")),
            )
        if block_type == "cond_or":
            return AnyTrigger(
                self._compile_condition(_require_child(block, "A", "first condition")),
                self._compile_condition(_require_child(block, "B", "second condition")),
            )
        if block_type == "cond_not":
            return NotTrigger(
                self._compile_condition(_require_child(block, "INNER", "condition"))
            )
        if block_type == "cond_command":
            raw_name = _required_text(block, "COMMAND", "Command name").strip()
            name = raw_name.replace("{prefix}", "").lstrip("!").strip()
            config = self.bot.config.commands
            return ChatCommandTrigger(
                config.prefix, name,
                admin_only=_choice(block, "WHO", "everyone") == "admin",
                admin_users=list(config.admin_users),
                allow_mods=config.allow_mods,
            )
        if block_type == "cond_first_message":
            return FirstMessageTrigger()
        if block_type == "cond_length":
            minimum = int(_number(block, "MIN", 0))
            maximum = int(_number(block, "MAX", 0))
            if minimum <= 0 and maximum <= 0:
                raise BlockError("bad_number",
                                 "Set a minimum or maximum message length.", block)
            if maximum and minimum > maximum:
                raise BlockError("bad_number",
                                 "Minimum length cannot exceed maximum.", block)
            return LengthTrigger(minimum, maximum)
        if block_type == "cond_var":
            name = _required_text(block, "VAR", "Variable name").strip()
            return VariableCompareTrigger(
                self.bot, name, _choice(block, "OP", "="), _text(block, "VALUE").strip(),
            )
        if block_type == "cond_dict":
            return DictCompareTrigger(
                self.bot,
                _required_text(block, "DICT", "Dictionary name").strip(),
                _text(block, "KEY", "{user}"),
                _choice(block, "OP", "exists"),
                _text(block, "VALUE"),
            )
        if block_type == "cond_event_game":
            return EventGameTrigger(
                _required_text(block, "NAME", "Event name").strip(),
                _text(block, "USER").strip(),
            )
        if block_type == "cond_said_word":
            return SaidWordTrigger(_required_text(block, "WORD", "Word or phrase"))
        if block_type == "cond_viewer_count":
            return ViewerCountTrigger(
                self.bot, _choice(block, "OP", ">="),
                int(_number(block, "COUNT", 0)),
            )
        if block_type == "cond_on_sub":
            return TwitchEventTrigger("subscribe",
                                      int(_number(block, "MIN_TIER", 1)))
        if block_type == "cond_on_raid":
            return TwitchEventTrigger("raid",
                                      int(_number(block, "MIN_VIEWERS", 0)))
        if block_type == "cond_on_cheer":
            return TwitchEventTrigger("cheer",
                                      int(_number(block, "MIN_BITS", 1)))
        if block_type == "cond_unique_message":
            return UniqueMessageTrigger(self.bot)
        if block_type == "cond_emoji_count":
            return EmojiCountTrigger(_choice(block, "OP", ">="),
                                     int(_number(block, "COUNT", 1)))
        if block_type == "cond_sentiment":
            return SentimentTrigger(_choice(block, "LABEL", "negative"))
        if block_type == "cond_ai_judge":
            self._require_ai(block)
            expected = _text(block, "EXPECT", "yes").strip()
            options = _text(block, "OPTIONS")
            if options:
                names = [part.strip().lower() for part in
                         options.replace("|", ",").split(",") if part.strip()]
                if names and expected.lower() not in names:
                    raise BlockError(
                        "ai_bad_answer",
                        f"The expected answer '{expected}' is not one of the "
                        "possible answers.", block)
            return AIJudgeTrigger(
                self.bot,
                _required_text(block, "PROMPT", "Question"),
                expected or "yes",
                options,
            )
        raise BlockError("unknown_condition",
                         f"Unknown condition block '{block_type}'.", block)

    def _compile_contains(self, block: dict[str, Any]) -> Trigger:
        pattern = _required_text(block, "TEXT", "Text to look for")
        mode = _choice(block, "MODE", "contains")
        ignore_case = _check(block, "IGNORE_CASE")
        try:
            if mode == "regex":
                return KeywordTrigger(pattern, regex=True, ignore_case=ignore_case)
            if mode == "starts":
                return KeywordTrigger("^" + re.escape(pattern), regex=True,
                                      ignore_case=ignore_case)
            if mode == "ends":
                return KeywordTrigger(re.escape(pattern) + "$", regex=True,
                                      ignore_case=ignore_case)
            if mode == "word":
                return KeywordTrigger(pattern, whole_word=True,
                                      ignore_case=ignore_case)
            return KeywordTrigger(pattern, ignore_case=ignore_case)
        except re.error as exc:
            raise BlockError("bad_regex", f"Invalid regular expression: {exc}",
                             block, {"value": pattern}) from None

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def _compile_statements(self, block: dict[str, Any] | None) -> Action | None:
        actions: list[Action] = []
        current = block
        guard = 0
        while current is not None and guard < 500:
            guard += 1
            action = self._compile_action(current)
            if action is not None:
                actions.append(action)
            current = (current.get("next") or {}).get("block")
        if not actions:
            return None
        if len(actions) == 1:
            return actions[0]
        return SequenceAction(*actions)

    def _compile_action(self, block: dict[str, Any]) -> Action | None:
        block_type = str(block.get("type", ""))
        bot = self.bot

        if block_type == "act_send_chat":
            return send_chat(_required_text(block, "TEXT", "Message"))
        if block_type == "act_reply":
            return reply(_required_text(block, "TEXT", "Message"))
        if block_type == "act_announce":
            return announce(_required_text(block, "TEXT", "Announcement"),
                            color=_choice(block, "COLOR", "primary"))
        if block_type == "act_shoutout":
            return shoutout(_required_text(block, "USER", "User"))
        if block_type == "act_ban_author":
            return ban_author(_text(block, "REASON", "Chat chaos") or "Chat chaos")
        if block_type == "act_timeout_author":
            return timeout_author(
                int(_number(block, "SECONDS", 600)),
                _text(block, "REASON", "Chat chaos") or "Chat chaos",
            )
        if block_type == "act_ban_user":
            return ban_user(_required_text(block, "USER", "User"),
                            _text(block, "REASON", "Chat chaos") or "Chat chaos")
        if block_type == "act_timeout_user":
            return timeout_user(
                _required_text(block, "USER", "User"),
                int(_number(block, "SECONDS", 600)),
                _text(block, "REASON", "Chat chaos") or "Chat chaos",
            )
        if block_type == "act_unban_user":
            return unban_user(_required_text(block, "USER", "User"))
        if block_type == "act_delete_message":
            return delete_message()
        if block_type == "act_play_media":
            volume = _number(block, "VOLUME", 80)
            return play_media(
                _required_text(block, "PATH", "Media path"),
                source=_choice(block, "SOURCE", "auto"),
                volume=max(0.0, min(1.0, volume / 100.0)),
                duration=max(0.0, _number(block, "DURATION", 0)),
                position=self._position(block),
                title=_text(block, "TITLE"),
            )
        if block_type == "act_show_image":
            return show_image(
                _required_text(block, "PATH", "Image path"),
                duration=_number(block, "DURATION", 5),
                position=self._position(block),
                size=_choice(block, "SIZE", "contain"),
            )
        if block_type == "act_show_video":
            volume = _number(block, "VOLUME", 80)
            return show_video(
                _required_text(block, "PATH", "Video path"),
                duration=max(0.0, _number(block, "DURATION", 0)),
                position=self._position(block),
                volume=max(0.0, min(1.0, volume / 100.0)),
            )
        if block_type == "act_show_text":
            return show_text(
                _required_text(block, "TEXT", "Text"),
                duration=_number(block, "DURATION", 4),
                position=self._position(block, "bottom"),
                style=_choice(block, "STYLE", "caption"),
            )
        if block_type == "act_show_alert":
            return show_alert(
                _required_text(block, "TEXT", "Alert text"),
                duration=_number(block, "DURATION", 3),
                title=_text(block, "TITLE"),
            )
        if block_type == "act_speak":
            return speak(_required_text(block, "TEXT", "Text"),
                         voice=_text(block, "VOICE").strip())
        if block_type == "act_obs_scene":
            return obs_scene_action(_required_text(block, "SCENE", "Scene name"))
        if block_type == "act_obs_source":
            visible = _choice(block, "STATE", "show") != "hide"
            return set_source_visibility(
                _required_text(block, "SOURCE", "Source name"), visible,
                scene=_text(block, "SCENE").strip() or None,
            )
        if block_type == "act_obs_text":
            return set_obs_text(
                _required_text(block, "TEXT", "Text"),
                source=_text(block, "SOURCE").strip() or None,
            )
        if block_type == "act_obs_stop":
            return StopMediaAction()
        if block_type == "act_obs_request":
            return ObsRequestAction(
                _required_text(block, "REQUEST", "Request name"),
                _text(block, "FIELDS"),
            )
        if block_type == "act_wait":
            return wait_action(_number(block, "SECONDS", 1))
        if block_type == "act_log":
            return log_message(
                _text(block, "TEXT", "{name}: {content}"),
                LEVELS.get(_choice(block, "LEVEL", "info"), logging.INFO),
            )
        if block_type == "act_clear_overlay":
            return ClearOverlayAction()
        if block_type == "act_clear_media":
            return ClearMediaAction()
        if block_type == "act_raffle_start":
            return StartRaffleAction(
                max(0.0, _number(block, "DURATION", 120)),
                _text(block, "KEYWORD", "join").strip() or "join",
                max(1, int(_number(block, "WINNERS", 1))),
            )
        if block_type == "act_raffle_draw":
            return DrawRaffleAction()
        if block_type == "act_raffle_cancel":
            return CancelRaffleAction()
        if block_type == "act_poll_start":
            # One field per option (OPTION0, OPTION1, ...).  Older saved
            # workspaces used a single "A | B" OPTIONS field.
            options: list[str] = []
            index = 0
            while True:
                value = _text(block, f"OPTION{index}")
                if not value and _fields(block).get(f"OPTION{index}") is None:
                    break
                if value.strip():
                    options.append(value.strip())
                index += 1
                if index > 32:
                    break
            if not options:
                options = [o.strip() for o in
                           re.split(r"[|\n]", _text(block, "OPTIONS"))
                           if o.strip()]
            if len(options) < 2:
                raise BlockError("bad_options",
                                 "A poll needs at least two option fields.", block)
            return StartPollAction(
                _required_text(block, "QUESTION", "Poll question"),
                options[:8],
                max(0.0, _number(block, "DURATION", 120)),
            )
        if block_type == "act_poll_end":
            return EndPollAction()
        if block_type == "act_set_var":
            return SetVariableAction(
                bot, _required_text(block, "VAR", "Variable name").strip(),
                _text(block, "VALUE"),
            )
        if block_type == "act_set_var_random":
            low = _text(block, "MIN", "0").strip() or "0"
            high = _text(block, "MAX", "100").strip() or "100"
            return RandomVariableAction(
                bot, _required_text(block, "VAR", "Variable name").strip(),
                low, high,
            )
        if block_type == "act_change_var":
            return ChangeVariableAction(
                bot, _required_text(block, "VAR", "Variable name").strip(),
                _text(block, "AMOUNT", "1"),
            )
        if block_type == "act_dict_set":
            return DictSetAction(
                bot,
                _required_text(block, "DICT", "Dictionary name").strip(),
                _text(block, "KEY", "{user}"),
                _text(block, "VALUE"),
            )
        if block_type == "act_dict_default":
            return DictSetAction(
                bot,
                _required_text(block, "DICT", "Dictionary name").strip(),
                _text(block, "KEY", "{user}"),
                _text(block, "VALUE"),
                default_only=True,
            )
        if block_type == "act_dict_change":
            return DictChangeAction(
                bot,
                _required_text(block, "DICT", "Dictionary name").strip(),
                _text(block, "KEY", "{user}"),
                _text(block, "AMOUNT", "1"),
            )
        if block_type == "act_dict_delete":
            return DictDeleteAction(
                bot,
                _required_text(block, "DICT", "Dictionary name").strip(),
                _text(block, "KEY", "{user}"),
            )
        if block_type == "act_dict_clear":
            return DictClearAction(
                bot, _text(block, "DICT").strip(),
            )
        if block_type == "act_game_command":
            return GameCommandAction(
                _required_text(block, "NAME", "Command name").strip(),
                _text(block, "ARGS"),
            )
        if block_type == "act_ai_generate":
            self._require_ai(block)
            return AIGenerateAction(
                bot,
                _required_text(block, "PROMPT", "Prompt"),
                save_to=_text(block, "SAVE").strip(),
                system=_text(block, "SYSTEM"),
            )
        if block_type == "act_canvas_draw":
            return CanvasDrawAction(
                _choice(block, "SHAPE", "pixel"),
                _text(block, "COLOR", "#a970ff") or "#a970ff",
                x=_text(block, "X", "0"),
                y=_text(block, "Y", "0"),
                width=_text(block, "WIDTH", "0"),
                height=_text(block, "HEIGHT", "0"),
                size=_text(block, "SIZE", "0"),
                text=_text(block, "TEXT"),
            )
        if block_type == "act_canvas_clear":
            return CanvasClearAction()
        if block_type == "act_http":
            return HttpRequestAction(
                _choice(block, "METHOD", "GET"),
                _required_text(block, "URL", "URL"),
                body=_text(block, "BODY"),
                content_type=_choice(block, "CONTENT_TYPE", "application/json"),
                headers=_text(block, "HEADERS"),
                save_to_var=_text(block, "SAVE_VAR").strip(),
            )
        if block_type == "act_print_code":
            code = _required_text(block, "CODE", "Python code")
            try:
                return PythonCodeAction(code)
            except SyntaxError as exc:
                raise BlockError("bad_python",
                                 f"Python syntax error: {exc.msg} (line {exc.lineno}).",
                                 block) from None
        if block_type == "act_if":
            condition_block = _nested(block, "CONDITION")
            if condition_block is None:
                raise BlockError("missing_condition",
                                 "The if-block needs a condition.", block)
            then_block = _nested(block, "DO")
            then_action = self._compile_statements(then_block)
            else_action = self._compile_statements(_nested(block, "ELSE"))

            # Extra "else if" branches added from the block's context menu are
            # compiled into a nested ConditionalAction chain, newest last.
            branches: list[tuple[dict[str, Any], Any]] = []
            index = 0
            while _nested(block, f"ELSEIF_CONDITION{index}") is not None \
                    or _nested(block, f"ELSEIF_DO{index}") is not None:
                branch_condition = _nested(block, f"ELSEIF_CONDITION{index}")
                if branch_condition is None:
                    raise BlockError("missing_condition",
                                     "An “else if” branch needs a condition.",
                                     block)
                branch_action = self._compile_statements(
                    _nested(block, f"ELSEIF_DO{index}"))
                if branch_action is None:
                    raise BlockError("no_actions",
                                     "An “else if” branch needs at least one "
                                     "action.", block)
                branches.append(
                    (self._compile_condition(branch_condition), branch_action))
                index += 1

            for branch_condition, branch_action in reversed(branches):
                else_action = ConditionalAction(
                    branch_condition, branch_action, else_action)

            if then_action is None and else_action is None:
                raise BlockError("no_actions",
                                 "The if-block needs at least one action.", block)
            return ConditionalAction(
                self._compile_condition(condition_block), then_action, else_action,
            )
        if block_type == "act_repeat":
            times = int(_number(block, "TIMES", 3))
            inner = self._compile_statements(_nested(block, "DO"))
            if inner is None:
                raise BlockError("no_actions", "The repeat block needs actions.", block)
            if times < 1:
                raise BlockError("bad_number", "Repeat count must be at least 1.", block)
            return RepeatAction(times, inner)
        if block_type == "act_random_branch":
            # New shape: PCT0/DO0, PCT1/DO1, ... (percentages are relative).
            branches: list[tuple[float, Any]] = []
            index = 0
            while _nested(block, f"DO{index}") is not None \
                    or _fields(block).get(f"PCT{index}") is not None:
                action = self._compile_statements(_nested(block, f"DO{index}"))
                if action is not None:
                    branches.append((_number(block, f"PCT{index}", 50), action))
                index += 1
                if index > 24:
                    break
            if branches:
                if not any(weight > 0 for weight, _ in branches):
                    for i in range(len(branches)):
                        branches[i] = (1.0, branches[i][1])
                return RandomBranchAction(branches=branches)
            # Backwards compatibility with workspaces saved before the
            # percentage shape (statement inputs named A and B).
            first = self._compile_statements(_nested(block, "A"))
            second = self._compile_statements(_nested(block, "B"))
            if first is None and second is None:
                raise BlockError("no_actions",
                                 "The random block needs at least one branch.", block)
            return RandomBranchAction(first, second)
        if block_type == "act_call_function":
            raw_name = _required_text(block, "FUNC", "Function").strip()
            function = self.functions.get(raw_name.lower())
            if function is None:
                raise BlockError(
                    "unknown_function",
                    f"There is no function named '{raw_name}'. Add a function "
                    "block with that name first.",
                    block, {"name": raw_name})
            args = split_call_args(_text(block, "ARGS"))
            if len(args) != len(function.params):
                raise BlockError(
                    "bad_call_args",
                    f"'{raw_name}' expects {len(function.params)} argument(s), "
                    f"but got {len(args)}.",
                    block,
                    {"name": raw_name, "expected": len(function.params),
                     "got": len(args)})
            return CallUserFunctionAction(function, args)

        raise BlockError("unknown_action",
                         f"Unknown action block '{block_type}'.", block)

    # ------------------------------------------------------------------
    def _issue(self, level: str, code: str, block: dict[str, Any],
               message: str, params: dict[str, Any] | None = None) -> None:
        self.program.issues.append(Issue(
            level=level, code=code, block_id=block.get("id", ""),
            message=message, params=params or {},
        ))

    @staticmethod
    def _count_actions(action: Action | None) -> int:
        if action is None:
            return 0
        if isinstance(action, SequenceAction):
            return len(action.actions)
        return 1


def _require_child(block: dict[str, Any], input_name: str, label: str) -> dict[str, Any]:
    child = _nested(block, input_name)
    if child is None:
        raise BlockError("missing_condition", f"Connect a {label}.", block)
    return child


def _split_list(raw: str) -> list[str]:
    parts = re.split(r"[,;\s]+", raw or "")
    return [p.strip().lstrip("@").lower() for p in parts if p.strip()]


def _normalise_workspace(workspace: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(workspace, dict):
        return {}
    if "workspace" in workspace and isinstance(workspace["workspace"], dict):
        return workspace["workspace"]
    return workspace


def compile_program(bot: "InteractiveBot",
                    workspace: dict[str, Any] | None) -> CompiledProgram:
    """Convenience wrapper around :class:`ProgramCompiler`."""
    return ProgramCompiler(bot).compile(workspace)
