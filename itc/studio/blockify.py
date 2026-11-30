"""Turn compiled Studio rules back into Blockly workspace JSON.

The Studio can show examples as real editor blocks instead of a text outline.
The DSL compiler already builds the full trigger/action tree, so this module
only has to translate those objects into the same JSON that
``Blockly.serialization.workspaces.save`` produces.
"""

from __future__ import annotations

import logging
from typing import Any, Iterable

from ..actions import Action, SequenceAction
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
from .compiler import CompiledProgram
from .extras import (
    AIGenerateAction,
    AIJudgeTrigger,
    AlwaysTrigger,
    CallUserFunctionAction,
    CancelRaffleAction,
    CanvasClearAction,
    CanvasDrawAction,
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
    RoleTrigger,
    SaidWordTrigger,
    SentimentTrigger,
    SetVariableAction,
    StartPollAction,
    StartRaffleAction,
    StopMediaAction,
    TwitchEventTrigger,
    UniqueMessageTrigger,
    UserFunctionAction,
    VariableCompareTrigger,
    ViewerCountTrigger,
    WaitAction,
)

_POSITION_KEYS = ("center", "top", "bottom", "left", "right", "full", "custom")
_SOURCE_KEYS = ("auto", "obs", "overlay")
_STYLE_KEYS = ("caption", "huge", "quiet")
_SIZE_KEYS = ("contain", "cover")
_COLOUR_KEYS = ("primary", "blue", "green", "orange", "purple")
_CANVAS_KEYS = ("pixel", "rect", "line", "text")
_HTTP_KEYS = ("GET", "POST", "PUT", "DELETE", "PATCH")
_LOG_LEVELS = {
    logging.DEBUG: "debug",
    logging.INFO: "info",
    logging.WARNING: "warning",
    logging.ERROR: "error",
}


def _field(value: Any) -> Any:
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    return value


def _block(block_type: str, fields: dict[str, Any] | None = None,
           inputs: dict[str, dict[str, Any]] | None = None,
           extra_state: dict[str, Any] | None = None) -> dict[str, Any]:
    block: dict[str, Any] = {"type": block_type}
    if fields:
        block["fields"] = {key: _field(value) for key, value in fields.items()}
    if inputs:
        block["inputs"] = inputs
    if extra_state is not None:
        block["extraState"] = extra_state
    return block


def _input(value: dict[str, Any] | None) -> dict[str, Any] | None:
    if value is None:
        return None
    return {"block": value}


def _statement(value: dict[str, Any] | None) -> dict[str, Any] | None:
    return _input(value)


def _chain(actions: Iterable[dict[str, Any]]) -> dict[str, Any] | None:
    head: dict[str, Any] | None = None
    tail: dict[str, Any] | None = None
    for action in actions:
        if action is None:
            continue
        if head is None:
            head = action
            tail = action
        else:
            assert tail is not None
            tail["next"] = {"block": action}
            tail = action
    return head


def _join_choice(value: Any, allowed: tuple[str, ...], default: str) -> str:
    text = str(value or "").strip().lower()
    return text if text in allowed else default


def _trigger(trigger: Trigger | None) -> dict[str, Any] | None:
    if trigger is None:
        return None
    if isinstance(trigger, AlwaysTrigger):
        return _block("cond_always")
    if isinstance(trigger, CooldownTrigger):
        inner = _trigger(trigger.trigger)
        inputs = {"INNER": _input(inner)} if inner else None
        return _block("cond_cooldown", {
            "SECONDS": trigger.seconds,
            "PER_USER": not trigger.global_cooldown,
        }, inputs)
    if isinstance(trigger, OnceTrigger):
        inner = _trigger(trigger.trigger)
        inputs = {"INNER": _input(inner)} if inner else None
        return _block("cond_once", {}, inputs)
    if isinstance(trigger, NotTrigger):
        inner = _trigger(trigger.trigger)
        inputs = {"INNER": _input(inner)} if inner else None
        return _block("cond_not", {}, inputs)
    if isinstance(trigger, AnyTrigger):
        return _combine("cond_or", "A", "B", trigger.triggers)
    if isinstance(trigger, AllTrigger):
        return _combine("cond_and", "A", "B", trigger.triggers)
    if isinstance(trigger, KeywordTrigger):
        return _keyword(trigger)
    if isinstance(trigger, UserTrigger):
        return _block("cond_from_user", {
            "USERS": ",".join(sorted(trigger.users)),
        })
    if isinstance(trigger, EveryNthMessage):
        return _block("cond_nth", {"N": trigger.n, "MODE": "every"})
    if isinstance(trigger, NthMessage):
        return _block("cond_nth", {"N": trigger.n, "MODE": "exactly"})
    if isinstance(trigger, RandomChanceTrigger):
        return _block("cond_random", {"PERCENT": round(trigger.p * 100, 4)})
    if isinstance(trigger, BurstTrigger):
        return _block("cond_burst", {
            "COUNT": trigger.count, "SECONDS": trigger.seconds,
        })
    if isinstance(trigger, RoleTrigger):
        roles = sorted(trigger.roles)
        return _block("cond_role", {"ROLE": roles[0] if roles else "regular"})
    if isinstance(trigger, ChatCommandTrigger):
        return _block("cond_command", {
            "COMMAND": trigger.command,
            "WHO": "admin" if trigger.admin_only else "everyone",
        })
    if isinstance(trigger, FirstMessageTrigger):
        return _block("cond_first_message")
    if isinstance(trigger, LengthTrigger):
        return _block("cond_length", {
            "MIN": trigger.minimum, "MAX": trigger.maximum,
        })
    if isinstance(trigger, ViewerCountTrigger):
        return _block("cond_viewer_count", {
            "OP": trigger.operator, "COUNT": trigger.count,
        })
    if isinstance(trigger, TwitchEventTrigger):
        if trigger.kind == "subscribe":
            return _block("cond_on_sub", {"MIN_TIER": trigger.min_value or 1})
        if trigger.kind == "raid":
            return _block("cond_on_raid", {"MIN_VIEWERS": trigger.min_value})
        if trigger.kind == "cheer":
            return _block("cond_on_cheer", {"MIN_BITS": trigger.min_value or 1})
        return _block("cond_always")
    if isinstance(trigger, UniqueMessageTrigger):
        return _block("cond_unique_message")
    if isinstance(trigger, EmojiCountTrigger):
        return _block("cond_emoji_count", {
            "OP": trigger.operator, "COUNT": trigger.count,
        })
    if isinstance(trigger, SentimentTrigger):
        return _block("cond_sentiment", {"LABEL": trigger.label})
    if isinstance(trigger, AIJudgeTrigger):
        return _block("cond_ai_judge", {
            "PROMPT": trigger.prompt,
            "EXPECT": trigger.expected,
            "OPTIONS": ", ".join(trigger.options),
        })
    if isinstance(trigger, EventGameTrigger):
        return _block("cond_event_game", {
            "NAME": trigger.event_name, "USER": trigger.user,
        })
    if isinstance(trigger, SaidWordTrigger):
        return _block("cond_said_word", {"WORD": "|".join(trigger.phrases)})
    if isinstance(trigger, VariableCompareTrigger):
        return _block("cond_var", {
            "VAR": trigger.var_name, "OP": trigger.operator,
            "VALUE": trigger.value,
        })
    if isinstance(trigger, DictCompareTrigger):
        return _block("cond_dict", {
            "DICT": trigger.dict_name, "KEY": trigger.key,
            "OP": trigger.operator, "VALUE": trigger.value,
        })
    return _block("cond_always")


def _combine(block_type: str, first: str, second: str,
             triggers: list[Trigger]) -> dict[str, Any] | None:
    if not triggers:
        return None
    if len(triggers) == 1:
        return _trigger(triggers[0])
    head = _trigger(triggers[0])
    rest = _combine(block_type, first, second, triggers[1:])
    if head is None or rest is None:
        return head or rest
    inputs = {first: _input(head), second: _input(rest)}
    return _block(block_type, {}, inputs)


def _keyword(trigger: KeywordTrigger) -> dict[str, Any]:
    pattern = trigger.pattern
    mode = "contains"
    text = pattern
    if trigger.regex:
        if pattern.startswith("^") and pattern.endswith("$"):
            mode = "regex"
            text = pattern
        elif pattern.startswith("^"):
            mode = "starts"
            text = pattern[1:]
        elif pattern.endswith("$"):
            mode = "ends"
            text = pattern[:-1]
        else:
            mode = "regex"
    elif trigger.whole_word:
        mode = "word"
    return _block("cond_contains", {
        "MODE": mode,
        "TEXT": text,
        "IGNORE_CASE": trigger.ignore_case,
    })


def _meta_fields(action: Action) -> tuple[str, dict[str, Any]] | None:
    meta = getattr(action, "dsl_meta", None)
    if not isinstance(meta, dict):
        return None
    block_type = str(meta.get("type") or "")
    if not block_type:
        return None
    fields = meta.get("fields") or {}
    return block_type, dict(fields)


def _action(action: Action | None) -> dict[str, Any] | None:
    if action is None:
        return None
    if isinstance(action, SequenceAction):
        return _chain(_action(item) for item in action.actions)
    if isinstance(action, ConditionalAction):
        condition = _trigger(action.condition)
        inputs: dict[str, Any] = {}
        if condition:
            inputs["CONDITION"] = _input(condition)
        then_part = _action(action.action)
        else_part = _action(action.else_action)
        if then_part:
            inputs["DO"] = _statement(then_part)
        if else_part:
            inputs["ELSE"] = _statement(else_part)
        return _block("act_if", {}, inputs)
    if isinstance(action, RepeatAction):
        inner = _action(action.action)
        inputs = {"DO": _statement(inner)} if inner else None
        return _block("act_repeat", {"TIMES": action.times}, inputs)
    if isinstance(action, RandomBranchAction):
        return _random_branch(action.branches)
    if isinstance(action, CallUserFunctionAction):
        return _block("act_call_function", {
            "FUNC": action.function.fn_name,
            "ARGS": ", ".join(action.args),
        })
    if isinstance(action, StartRaffleAction):
        return _block("act_raffle_start", {
            "DURATION": action.duration, "KEYWORD": action.keyword,
            "WINNERS": action.winners,
        })
    if isinstance(action, DrawRaffleAction):
        return _block("act_raffle_draw")
    if isinstance(action, CancelRaffleAction):
        return _block("act_raffle_cancel")
    if isinstance(action, StartPollAction):
        fields: dict[str, Any] = {
            "QUESTION": action.question, "DURATION": action.duration,
        }
        for index in range(8):
            fields[f"OPTION{index}"] = (
                action.options[index] if index < len(action.options) else ""
            )
        return _block("act_poll_start", fields,
                      extra_state={"optionCount": max(2, len(action.options))})
    if isinstance(action, EndPollAction):
        return _block("act_poll_end")
    if isinstance(action, SetVariableAction):
        return _block("act_set_var", {
            "VAR": action.var_name, "VALUE": action.value,
        })
    if isinstance(action, RandomVariableAction):
        return _block("act_set_var_random", {
            "VAR": action.var_name, "MIN": action.low, "MAX": action.high,
        })
    if isinstance(action, ChangeVariableAction):
        return _block("act_change_var", {
            "VAR": action.var_name, "AMOUNT": action.amount,
        })
    if isinstance(action, DictSetAction):
        block_type = "act_dict_default" if action.default_only else "act_dict_set"
        return _block(block_type, {
            "DICT": action.dict_name, "KEY": action.key, "VALUE": action.value,
        })
    if isinstance(action, DictChangeAction):
        return _block("act_dict_change", {
            "DICT": action.dict_name, "KEY": action.key,
            "AMOUNT": action.amount,
        })
    if isinstance(action, DictDeleteAction):
        return _block("act_dict_delete", {
            "DICT": action.dict_name, "KEY": action.key,
        })
    if isinstance(action, DictClearAction):
        return _block("act_dict_clear", {"DICT": action.dict_name})
    if isinstance(action, HttpRequestAction):
        return _block("act_http", {
            "METHOD": _join_choice(action.method, _HTTP_KEYS, "GET"),
            "URL": action.url,
            "BODY": action.body,
            "HEADERS": action.headers,
            "CONTENT_TYPE": action.content_type,
            "SAVE_VAR": action.save_to_var,
        })
    if isinstance(action, ObsRequestAction):
        return _block("act_obs_request", {
            "REQUEST": action.request_name, "FIELDS": action.fields,
        })
    if isinstance(action, PythonCodeAction):
        return _block("act_print_code", {"CODE": action.code})
    if isinstance(action, CanvasDrawAction):
        return _block("act_canvas_draw", {
            "SHAPE": _join_choice(action.shape, _CANVAS_KEYS, "pixel"),
            "X": action.x, "Y": action.y,
            "WIDTH": action.width, "HEIGHT": action.height,
            "SIZE": action.size, "COLOR": action.color, "TEXT": action.text,
        })
    if isinstance(action, CanvasClearAction):
        return _block("act_canvas_clear")
    if isinstance(action, ClearOverlayAction):
        return _block("act_clear_overlay")
    if isinstance(action, ClearMediaAction):
        return _block("act_clear_media")
    if isinstance(action, StopMediaAction):
        return _block("act_obs_stop")
    if isinstance(action, WaitAction):
        return _block("act_wait", {"SECONDS": action.seconds})
    if isinstance(action, GameCommandAction):
        return _block("act_game_command", {
            "NAME": action.command, "ARGS": action.args,
        })
    if isinstance(action, AIGenerateAction):
        return _block("act_ai_generate", {
            "PROMPT": action.prompt, "SYSTEM": action.system,
            "SAVE": action.save_to,
        })
    meta = _meta_fields(action)
    if meta is not None:
        block_type, fields = meta
        if block_type in ("act_show_video", "act_play_media"):
            if "VOLUME" in fields:
                fields["VOLUME"] = round(float(fields["VOLUME"]), 4)
        return _block(block_type, fields)
    return None


def _random_branch(branches: list[tuple[float, Action | None]]
                   ) -> dict[str, Any] | None:
    usable = [(weight, action) for weight, action in branches
              if weight > 0]
    if not usable:
        return None
    if len(usable) == 1:
        return _action(usable[0][1])
    first_weight, first_action = usable[0]
    if len(usable) == 2:
        second_weight, second_action = usable[1]
        inputs: dict[str, Any] = {}
        do0 = _action(first_action)
        do1 = _action(second_action)
        if do0:
            inputs["DO0"] = _statement(do0)
        if do1:
            inputs["DO1"] = _statement(do1)
        return _block("act_random_branch", {
            "PCT0": round(first_weight, 4),
            "PCT1": round(second_weight, 4),
        }, inputs)
    # Three or more branches become a nested two-way split.  Weights are
    # relative, so 70 / (25+5) at the top is equivalent to 70 / 25 / 5.
    rest = _random_branch(usable[1:])
    rest_weight = sum(weight for weight, _ in usable[1:])
    inputs = {}
    do0 = _action(first_action)
    if do0:
        inputs["DO0"] = _statement(do0)
    if rest:
        inputs["DO1"] = _statement(rest)
    return _block("act_random_branch", {
        "PCT0": round(first_weight, 4),
        "PCT1": round(rest_weight, 4),
    }, inputs)


def _rule(action: Action, trigger: Trigger | None, name: str,
          x: int, y: int) -> dict[str, Any]:
    body = _action(action)
    condition = _trigger(trigger)
    inputs: dict[str, Any] = {}
    if condition:
        inputs["CONDITION"] = _input(condition)
    if body:
        inputs["DO"] = _statement(body)
    block = _block("itc_rule", {"NAME": name}, inputs)
    block["x"] = x
    block["y"] = y
    return block


def _function(function: UserFunctionAction, x: int, y: int) -> dict[str, Any]:
    body = _action(function.body)
    inputs: dict[str, Any] = {}
    if body:
        inputs["DO"] = _statement(body)
    block = _block("itc_function", {
        "NAME": function.fn_name, "PARAMS": ", ".join(function.params),
    }, inputs)
    block["x"] = x
    block["y"] = y
    return block


def program_to_workspace(program: CompiledProgram) -> dict[str, Any]:
    """Return a Blockly workspace JSON document for a compiled DSL program."""
    blocks: list[dict[str, Any]] = []
    y = 40
    for function in getattr(program, "functions", []) or []:
        blocks.append(_function(function, 40, y))
        y += 240
    for rule in program.rules:
        blocks.append(_rule(rule.action, rule.trigger, rule.name, 40, y))
        y += 240
    return {
        "blocks": {
            "languageVersion": 0,
            "blocks": blocks,
        }
    }


__all__ = ["program_to_workspace"]
