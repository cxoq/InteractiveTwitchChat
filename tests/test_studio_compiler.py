"""Compiler tests: the Blockly workspace contract used by the Studio UI."""

from __future__ import annotations

import re
import unittest
from pathlib import Path
from types import SimpleNamespace

from itc.studio.compiler import ProgramCompiler
from itc.studio.defaults import starter_workspace
from itc.studio.extras import ChatCommandTrigger
from itc.triggers import NthMessage


class _StubBot:
    """The compiler only reads command settings for a few blocks."""

    def __init__(self) -> None:
        self.config = SimpleNamespace(commands=SimpleNamespace(
            prefix="!", admin_users=[], allow_mods=True))


def _compile(workspace):
    return ProgramCompiler(_StubBot()).compile(workspace)


def _rule(name="Test rule", condition=None, action=None):
    rule = {"type": "itc_rule", "id": "rule-1",
            "fields": {"NAME": name}, "inputs": {}}
    if condition is not None:
        rule["inputs"]["CONDITION"] = {"block": condition}
    if action is not None:
        rule["inputs"]["DO"] = {"block": action}
    return rule


def _workspace(*blocks):
    return {"workspace": {"blocks": {
        "languageVersion": 0, "blocks": list(blocks)}}}


class StarterProgramTest(unittest.TestCase):

    def test_starter_program_compiles_two_rules(self):
        program = _compile(starter_workspace())

        self.assertFalse(program.has_errors)
        self.assertEqual(len(program.rules), 2)
        self.assertEqual([rule.name for rule in program.rules], [
            "Welcome new chatters", "Every 100th message"])

        greeting, counter = program.rules
        self.assertIsInstance(greeting.trigger, ChatCommandTrigger)
        self.assertEqual(greeting.action.name, "send_chat")
        self.assertIsInstance(counter.trigger, NthMessage)
        self.assertEqual(counter.action.name, "show_text")

    def test_block_fields_map_to_trigger_values(self):
        command = {"type": "cond_command", "id": "c1",
                   "fields": {"COMMAND": "hype", "WHO": "everyone"}}
        program = _compile(_workspace(_rule(
            condition=command,
            action={"type": "act_reply", "id": "a1",
                    "fields": {"TEXT": "Hype!"}},
        )))

        self.assertFalse(program.has_errors)
        trigger = program.rules[0].trigger
        self.assertEqual(trigger.command, "hype")
        self.assertEqual(trigger.prefix, "!")


class CompilerIssuesTest(unittest.TestCase):

    def test_missing_action_reports_issue_on_rule_block(self):
        program = _compile(_workspace(_rule(
            condition={"type": "cond_always", "id": "c1"},
        )))

        self.assertTrue(program.has_errors)
        self.assertEqual(program.rules, [])
        issue = program.errors[0]
        self.assertEqual(issue.code, "no_actions")
        self.assertEqual(issue.block_id, "rule-1")
        self.assertEqual(issue.to_dict()["blockId"], "rule-1")

    def test_bad_number_reports_issue_on_condition_block(self):
        program = _compile(_workspace(_rule(
            condition={"type": "cond_nth", "id": "nth",
                       "fields": {"N": "0", "MODE": "exactly"}},
            action={"type": "act_send_chat", "id": "a1",
                    "fields": {"TEXT": "hi"}},
        )))

        self.assertTrue(program.has_errors)
        self.assertEqual(program.errors[0].code, "bad_number")
        self.assertEqual(program.errors[0].block_id, "rule-1")

    def test_non_rule_top_level_block_is_a_warning(self):
        stray = {"type": "act_send_chat", "id": "stray",
                 "fields": {"TEXT": "orphan"}}
        program = _compile(_workspace(stray))

        self.assertFalse(program.has_errors)
        self.assertEqual(program.rules, [])
        warning = program.issues[0]
        self.assertEqual(warning.level, "warning")
        self.assertEqual(warning.code, "top_level_block")


class WorkspaceShapeTest(unittest.TestCase):

    def test_statement_chain_compiles_in_order(self):
        first = {"type": "act_send_chat", "id": "s1",
                 "fields": {"TEXT": "one"}}
        second = {"type": "act_reply", "id": "s2",
                  "fields": {"TEXT": "two"},
                  "next": {"block": None}}
        first["next"] = {"block": second}
        program = _compile(_workspace(_rule(
            condition={"type": "cond_always", "id": "c1"},
            action=first,
        )))

        self.assertFalse(program.has_errors)
        action = program.rules[0].action
        self.assertEqual(len(action.actions), 2)

    def test_empty_workspaces_are_valid(self):
        for workspace in (None, {}, {"workspace": {}}):
            with self.subTest(workspace=workspace):
                program = _compile(workspace)
                self.assertEqual(program.rules, [])
                self.assertFalse(program.has_errors)


class BlockCatalogTest(unittest.TestCase):
    """Every block offered in the Studio palette must have a compiler branch.

    Blockly itself runs in the browser, so the catalog is checked here by
    reading the JavaScript sources: a block that is visible in the toolbox but
    unknown to the compiler fails validation with "block is not recognised".
    """

    @classmethod
    def setUpClass(cls):
        cls.root = Path(__file__).resolve().parents[1]
        cls.blocks_js = (cls.root / "studio_ui" / "js" / "blocks.js").read_text(
            encoding="utf-8")
        cls.compiler_py = (cls.root / "itc" / "studio" / "compiler.py").read_text(
            encoding="utf-8")
        cls.i18n_js = (cls.root / "studio_ui" / "js" / "i18n.js").read_text(
            encoding="utf-8")
        cls.catalog = set(re.findall(
            r'def\("[a-z]+",\s*"([a-z0-9_]+)"', cls.blocks_js))

    def test_catalog_is_not_empty(self):
        self.assertGreaterEqual(len(self.catalog), 50)

    def test_every_catalog_block_has_a_compiler_branch(self):
        handled = set(re.findall(
            r'block_type == "([a-z0-9_]+)"', self.compiler_py))
        handled.add("itc_rule")  # top-level rule, dispatched before block_type
        handled.add("itc_function")  # top-level function, dispatched early
        missing = sorted(self.catalog - handled)
        self.assertEqual(missing, [], (
            "Blocks in the palette with no compiler branch: %s" % missing))

    def test_every_catalog_block_has_english_and_turkish_text(self):
        missing = []
        for block_type in sorted(self.catalog):
            block_keys = self.i18n_js.count('"blk.%s.' % block_type)
            tip_keys = self.i18n_js.count('"tip.%s"' % block_type)
            if block_keys < 2 or tip_keys < 2:
                missing.append((block_type, block_keys, tip_keys))
        self.assertEqual(missing, [], (
            "Blocks missing EN/TR labels or tooltips: %s" % missing))


if __name__ == "__main__":
    unittest.main()
