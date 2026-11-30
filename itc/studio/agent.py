"""Studio AI agent: turns a plain-language request into rules.

The agent asks the configured AI provider for two things at once:

* ``code``  — a snippet for the Code tab (the simple rule language), and
* ``plan``  — a small JSON description that :func:`plan_to_workspace`
  converts into real Blockly blocks for the Block tab.

Keeping the conversion on our side means the blocks always use the same
field names the compiler expects; the model never invents block JSON.
"""

from __future__ import annotations

import json
import re
from typing import Any

# Block types the agent is allowed to place in a plan, with the field names
# accepted for each one.  Keeping this list explicit protects the workspace
# from unknown or half-invented blocks.
CONDITIONS: dict[str, set[str]] = {
    "cond_always": set(),
    "cond_contains": {"TEXT", "MODE", "IGNORE_CASE"},
    "cond_first_message": set(),
    "cond_unique_message": set(),
    "cond_command": {"COMMAND", "WHO"},
    "cond_from_user": {"USERS"},
    "cond_role": {"ROLE"},
    "cond_random": {"PERCENT"},
    "cond_nth": {"N", "MODE"},
    "cond_length": {"MIN", "MAX"},
    "cond_burst": {"COUNT", "SECONDS"},
    "cond_said_word": {"WORD"},
    "cond_var": {"VAR", "OP", "VALUE"},
    "cond_dict": {"DICT", "KEY", "OP", "VALUE"},
    "cond_viewer_count": {"OP", "COUNT"},
    "cond_emoji_count": {"OP", "COUNT"},
    "cond_sentiment": {"LABEL"},
    "cond_on_sub": {"MIN_TIER"},
    "cond_on_raid": {"MIN_VIEWERS"},
    "cond_on_cheer": {"MIN_BITS"},
    "cond_event_game": {"NAME", "USER"},
    "cond_ai_judge": {"PROMPT", "EXPECT", "OPTIONS"},
}

ACTIONS: dict[str, set[str]] = {
    "act_send_chat": {"TEXT"},
    "act_reply": {"TEXT"},
    "act_announce": {"TEXT", "COLOR"},
    "act_shoutout": {"USER"},
    "act_delete_message": set(),
    "act_timeout_author": {"SECONDS", "REASON"},
    "act_ban_author": {"REASON"},
    "act_timeout_user": {"USER", "SECONDS", "REASON"},
    "act_ban_user": {"USER", "REASON"},
    "act_unban_user": {"USER"},
    "act_play_media": {"PATH", "SOURCE", "VOLUME", "DURATION", "POSITION",
                       "TITLE", "X", "Y"},
    "act_show_image": {"PATH", "DURATION", "POSITION", "SIZE", "X", "Y"},
    "act_show_video": {"PATH", "DURATION", "POSITION", "VOLUME", "X", "Y"},
    "act_show_text": {"TEXT", "DURATION", "POSITION", "STYLE", "X", "Y"},
    "act_show_alert": {"TEXT", "DURATION", "TITLE"},
    "act_speak": {"TEXT", "VOICE"},
    "act_clear_overlay": set(),
    "act_clear_media": set(),
    "act_obs_scene": {"SCENE"},
    "act_obs_source": {"SOURCE", "STATE", "SCENE"},
    "act_obs_text": {"TEXT", "SOURCE"},
    "act_obs_stop": set(),
    "act_raffle_start": {"DURATION", "KEYWORD", "WINNERS"},
    "act_raffle_draw": set(),
    "act_raffle_cancel": set(),
    "act_poll_start": {"QUESTION", "DURATION"},
    "act_poll_end": set(),
    "act_set_var": {"VAR", "VALUE"},
    "act_change_var": {"VAR", "OP", "VALUE"},
    "act_dict_set": {"DICT", "KEY", "VALUE"},
    "act_dict_default": {"DICT", "KEY", "VALUE"},
    "act_dict_change": {"DICT", "KEY", "AMOUNT"},
    "act_dict_delete": {"DICT", "KEY"},
    "act_dict_clear": {"DICT"},
    "act_wait": {"SECONDS"},
    "act_log": {"TEXT", "LEVEL"},
    "act_http": {"METHOD", "URL", "BODY", "CONTENT_TYPE", "HEADERS",
                 "SAVE_VAR"},
    "act_game_command": {"NAME", "ARGS"},
    "act_ai_generate": {"PROMPT", "SYSTEM", "SAVE"},
    "act_print_code": {"CODE"},
}

# Action types that carry nested action lists instead of/in addition to fields.
NESTED_ACTIONS = {"act_if", "act_repeat", "act_random_branch"}

FIELD_LIST = "\n".join(
    f"- {name}: {', '.join(sorted(fields)) or '(no fields)'}"
    for name, fields in sorted({**CONDITIONS, **ACTIONS}.items())
)

AGENT_SYSTEM = (
    "You are the rule designer of InteractiveTwitchChat, a Twitch chat bot. "
    "You turn a streamer's request into one or more chat rules. "
    "Answer with a single JSON object and nothing else."
)

AGENT_PROMPT = """Create Twitch chat rules for this request:
\"\"\"{request}\"\"\"

Return JSON in exactly this shape:
{{
  "reply": "one short sentence explaining what you built",
  "code": "the same rules in the simple rule language",
  "plan": {{
    "rules": [
      {{
        "name": "Short rule name",
        "when": {{"type": "cond_command", "fields": {{"COMMAND": "hello", "WHO": "everyone"}}}},
        "do": [
          {{"type": "act_reply", "fields": {{"TEXT": "Hello {{name}}!"}}}}
        ]
      }}
    ]
  }}
}}

Plan rules:
- Only use the block types listed below. Field names are fixed.
- A condition of type cond_and / cond_or has "a" and "b" conditions instead
  of fields; cond_not and cond_cooldown / cond_once use "child".
- Nested actions: act_if uses "condition", "do" and optional "else";
  act_repeat uses fields TIMES plus "do"; act_random_branch uses
  "branches": [{{"percent": 70, "do": [...]}}, ...].
- act_poll_start accepts "options": ["A", "B", ...] next to its fields.
- Placeholders such as {{name}}, {{content}} and {{count}} are allowed in text.
- For percentages in cond_random use 0-100.

Available blocks:
{blocks}

Rules for the "code" string:
- Use the simple rule language: "when <condition>" on its own line, then
  indented actions, blank line between rules.
- Markers: command !hello, contains "text", first message, user name,
  chance 10%, every 5 messages, message count is 3, viewer count >= 10,
  message feels negative, ai judges "question".
- Actions: reply "text", send chat "text", timeout 600 "reason",
  ban "reason", show text "text" for 3 seconds at top, play media "file",
  wait 2 seconds, set variable counter 0, log "text", ask ai "prompt"
  saving result in reply.
"""


def _clean_fields(spec: dict[str, Any], allowed: set[str]) -> dict[str, Any]:
    raw = spec.get("fields")
    if not isinstance(raw, dict):
        return {}
    return {str(key): value for key, value in raw.items()
            if str(key) in allowed and value is not None}


def _condition(spec: Any) -> dict[str, Any] | None:
    if not isinstance(spec, dict):
        return None
    block_type = str(spec.get("type", "")).strip()
    if block_type in ("cond_and", "cond_or"):
        first = _condition(spec.get("a"))
        second = _condition(spec.get("b"))
        if first is None or second is None:
            return None
        return {"type": block_type,
                "inputs": {"A": {"block": first}, "B": {"block": second}}}
    if block_type in ("cond_not", "cond_cooldown", "cond_once"):
        child = _condition(spec.get("child"))
        if child is None:
            return None
        fields = _clean_fields(spec, CONDITIONS.get(block_type, set()))
        block: dict[str, Any] = {"type": block_type,
                                 "inputs": {"INNER": {"block": child}}}
        if fields:
            block["fields"] = fields
        return block
    if block_type not in CONDITIONS:
        return None
    block = {"type": block_type}
    fields = _clean_fields(spec, CONDITIONS[block_type])
    if fields:
        block["fields"] = fields
    return block


def _chain(items: Any) -> dict[str, Any] | None:
    if not isinstance(items, list):
        return None
    blocks = []
    for item in items:
        block = _action(item)
        if block is not None:
            blocks.append(block)
    if not blocks:
        return None
    for current, following in zip(blocks, blocks[1:]):
        current["next"] = {"block": following}
    return blocks[0]


def _action(spec: Any) -> dict[str, Any] | None:
    if not isinstance(spec, dict):
        return None
    block_type = str(spec.get("type", "")).strip()
    if block_type not in ACTIONS and block_type not in NESTED_ACTIONS:
        return None
    block: dict[str, Any] = {"type": block_type}
    fields = _clean_fields(spec, ACTIONS.get(block_type, set()))
    if fields:
        block["fields"] = fields

    if block_type == "act_if":
        condition = _condition(spec.get("condition"))
        body = _chain(spec.get("do"))
        otherwise = _chain(spec.get("else"))
        if condition is None or body is None:
            return None
        block["inputs"] = {"CONDITION": {"block": condition},
                           "DO": {"block": body}}
        if otherwise is not None:
            block["inputs"]["ELSE"] = {"block": otherwise}
        block["extraState"] = {"hasElse": otherwise is not None}
        return block
    if block_type == "act_repeat":
        body = _chain(spec.get("do"))
        if body is None:
            return None
        block["inputs"] = {"DO": {"block": body}}
        return block
    if block_type == "act_random_branch":
        branches = spec.get("branches")
        if not isinstance(branches, list):
            return None
        inputs: dict[str, Any] = {}
        percent_index = 0
        for branch in branches:
            if not isinstance(branch, dict):
                continue
            body = _chain(branch.get("do"))
            if body is None:
                continue
            inputs[f"DO{percent_index}"] = {"block": body}
            try:
                percent = float(branch.get("percent", 50))
            except (TypeError, ValueError):
                percent = 50.0
            fields[f"PCT{percent_index}"] = percent
            percent_index += 1
        if percent_index == 0:
            return None
        if fields:
            block["fields"] = fields
        block["inputs"] = inputs
        block["extraState"] = {"branchCount": percent_index}
        return block

    if block_type == "act_poll_start":
        options = spec.get("options")
        if isinstance(options, list):
            for index, option in enumerate(options[:8]):
                fields[f"OPTION{index}"] = str(option)
            block["fields"] = fields
            block["extraState"] = {"optionCount": max(2, min(8, len(options)))}
    return block


def plan_to_workspace(plan: Any) -> dict[str, Any]:
    """Convert an agent plan into a Blockly workspace serialization."""
    rules = []
    if isinstance(plan, dict):
        rules = plan.get("rules") or []
    elif isinstance(plan, list):
        rules = plan
    blocks: list[dict[str, Any]] = []
    for spec in rules if isinstance(rules, list) else []:
        if not isinstance(spec, dict):
            continue
        condition = _condition(spec.get("when") or spec.get("condition"))
        actions = _chain(spec.get("do") or spec.get("actions"))
        if condition is None or actions is None:
            continue
        block: dict[str, Any] = {
            "type": "itc_rule",
            "fields": {"NAME": str(spec.get("name") or "AI rule")[:60]},
            "inputs": {"CONDITION": {"block": condition},
                       "DO": {"block": actions}},
        }
        blocks.append(block)
    if not blocks:
        return {}
    for current, following in zip(blocks, blocks[1:]):
        current["next"] = {"block": following}
    return {"blocks": {"languageVersion": 0, "blocks": blocks}}


def parse_agent_reply(text: str) -> dict[str, Any]:
    """Pull the JSON object out of a model reply, tolerating code fences."""
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```[a-zA-Z]*\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        pass
    start = raw.find("{")
    end = raw.rfind("}")
    if start != -1 and end > start:
        try:
            data = json.loads(raw[start:end + 1])
            return data if isinstance(data, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


def agent_prompt(request: str) -> str:
    return AGENT_PROMPT.format(request=request.strip(), blocks=FIELD_LIST)


__all__ = [
    "ACTIONS", "CONDITIONS", "AGENT_SYSTEM", "agent_prompt",
    "parse_agent_reply", "plan_to_workspace",
]
