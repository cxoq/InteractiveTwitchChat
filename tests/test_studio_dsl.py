"""Tests for the Studio's simple English-like rule language."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from itc.studio.config_store import load_code, save_code
from itc.studio.dsl import EXAMPLES, STARTER_CODE, compile_dsl
from itc.studio.extras import (
    ChatCommandTrigger,
    ConditionalAction,
    RepeatAction,
    RoleTrigger,
)
from itc.triggers import (
    BurstTrigger,
    CooldownTrigger,
    EveryNthMessage,
    KeywordTrigger,
    NthMessage,
    OnceTrigger,
    RandomChanceTrigger,
)


class _StubBot:
    def __init__(self) -> None:
        self.config = SimpleNamespace(commands=SimpleNamespace(
            prefix="!", admin_users=[], allow_mods=True))


def _compile(source):
    return compile_dsl(_StubBot(), source)


class StarterCodeTest(unittest.TestCase):

    def test_starter_source_compiles(self):
        program = _compile(STARTER_CODE)

        self.assertFalse(program.has_errors)
        self.assertEqual(len(program.rules), 2)
        self.assertEqual(program.rules[0].action.name, "send_chat")
        self.assertIsInstance(program.rules[0].trigger, KeywordTrigger)
        self.assertIsInstance(program.rules[1].trigger, EveryNthMessage)

    def test_all_examples_compile_without_errors(self):
        for name, source in EXAMPLES.items():
            with self.subTest(example=name):
                program = _compile(source)
                self.assertFalse(
                    program.has_errors,
                    [issue.message for issue in program.errors],
                )
                self.assertGreaterEqual(len(program.rules), 1)


class ConditionTest(unittest.TestCase):

    def test_message_number_and_once(self):
        program = _compile(
            "when message number 1000 only once\n"
            "    say \"1000!\"\n")
        trigger = program.rules[0].trigger

        self.assertIsInstance(trigger, OnceTrigger)
        self.assertIsInstance(trigger.trigger, NthMessage)

    def test_natural_aliases_compile(self):
        aliases = (
            "when message is \"!dance\"\n    play media \"dance.mp4\"\n",
            "when message says \"hype\"\n    reply \"HYPE\"\n",
            "when chat says \"hype\"\n    reply \"HYPE\"\n",
            "when message count is 1000\n    say \"1000\"\n",
            "when message count is every 100\n    say \"100\"\n",
            "when always\n    ban the author because \"spam\"\n",
        )
        for source in aliases:
            with self.subTest(source=source.splitlines()[0]):
                program = _compile(source)
                self.assertFalse(
                    program.has_errors,
                    [issue.message for issue in program.errors],
                )

        exact = _compile(
            "when message is \"!dance\"\n    play media \"dance.mp4\"\n")
        trigger = exact.rules[0].trigger
        self.assertIsInstance(trigger, KeywordTrigger)
        self.assertTrue(trigger.regex)

    def test_command_with_global_cooldown(self):
        program = _compile(
            "when command \"!dance\" at most once every 10 seconds\n"
            "    play media \"dance.mp4\"\n")
        trigger = program.rules[0].trigger

        self.assertIsInstance(trigger, CooldownTrigger)
        self.assertIsInstance(trigger.trigger, ChatCommandTrigger)
        self.assertTrue(trigger.global_cooldown)

    def test_per_user_cooldown_is_not_global(self):
        program = _compile(
            "when message contains \"hype\" once per user every 30 seconds\n"
            "    reply \"HYPE\"\n")
        trigger = program.rules[0].trigger

        self.assertIsInstance(trigger, CooldownTrigger)
        self.assertFalse(trigger.global_cooldown)

    def test_random_chance_and_burst(self):
        chance = _compile("when randomly 25%\n    say \"x\"\n")
        self.assertIsInstance(chance.rules[0].trigger, RandomChanceTrigger)

        burst = _compile("when 15 messages in 5 seconds\n    say \"x\"\n")
        self.assertIsInstance(burst.rules[0].trigger, BurstTrigger)

    def test_role_and_admin_command(self):
        role = _compile("when from a moderator\n    say \"hi\"\n")
        self.assertIsInstance(role.rules[0].trigger, RoleTrigger)

        command = _compile(
            "when command \"!giveaway\" for admins\n"
            "    announce \"Go\"\n")
        trigger = command.rules[0].trigger
        self.assertIsInstance(trigger, ChatCommandTrigger)
        self.assertTrue(trigger.admin_only)

    def test_and_or_combine_conditions(self):
        program = _compile(
            "when message contains \"hello\" and from a subscriber\n"
            "    reply \"Hi sub!\"\n")
        self.assertFalse(program.has_errors)
        self.assertEqual(len(program.rules), 1)


class ActionTest(unittest.TestCase):

    def test_actions_render_placeholders(self):
        program = _compile(
            "when always\n"
            "    reply \"Hello {name}\"\n"
            "    announce \"Welcome!\" as green\n"
            "    timeout sender for 600 seconds because \"spam\"\n")
        action = program.rules[0].action

        self.assertEqual([a.name for a in action.actions],
                         ["send_chat", "announce", "timeout_author"])

    def test_repeat_and_if_blocks(self):
        program = _compile(
            "when command \"!roll\" for admins\n"
            "    repeat 3 times:\n"
            "        show text \"Rolling\" for 1 second\n"
            "        wait 1 second\n"
            "    if randomly 50%:\n"
            "        say \"Lucky!\"\n"
            "    else:\n"
            "        say \"Normal.\"\n")
        self.assertFalse(program.has_errors)
        actions = program.rules[0].action.actions

        self.assertIsInstance(actions[0], RepeatAction)
        self.assertEqual(actions[0].times, 3)
        self.assertIsInstance(actions[1], ConditionalAction)
        self.assertIsNotNone(actions[1].else_action)

    def test_poll_options_and_giveaway(self):
        program = _compile(
            "when command \"!poll\" for admins\n"
            "    start poll \"Pick one?\" with \"A\", \"B\", \"C\" for 60 seconds\n"
            "    start giveaway for 30 seconds keyword \"!join\" with 2 winners\n"
            "    end poll\n")
        self.assertFalse(program.has_errors)
        self.assertEqual(len(program.rules[0].action.actions), 3)


class ErrorTest(unittest.TestCase):

    def test_unknown_rule_reports_line(self):
        program = _compile("hello there\n    say \"x\"\n")

        self.assertTrue(program.has_errors)
        issue = program.errors[0]
        self.assertEqual(issue.code, "dsl_bad_rule")
        self.assertEqual(issue.line, 1)
        self.assertEqual(issue.to_dict()["line"], 1)

    def test_rule_without_actions(self):
        program = _compile("when message contains \"x\"\n")

        self.assertTrue(program.has_errors)
        self.assertEqual(program.errors[0].code, "dsl_no_actions")

    def test_bad_action_reports_its_line(self):
        program = _compile(
            "when always\n"
            "    say \"ok\"\n"
            "    jump around\n")

        self.assertTrue(program.has_errors)
        issue = program.errors[0]
        self.assertEqual(issue.code, "dsl_bad_action")
        self.assertEqual(issue.line, 3)

    def test_unclosed_quote(self):
        program = _compile("when always\n    say \"oops\n")

        self.assertTrue(program.has_errors)
        self.assertEqual(program.errors[0].code, "dsl_bad_string")

    def test_bad_regex(self):
        program = _compile(
            "when message matches \"[\" \n"
            "    say \"x\"\n")

        self.assertTrue(program.has_errors)
        self.assertEqual(program.errors[0].code, "dsl_bad_regex")


class CodeStorageTest(unittest.TestCase):

    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            self.assertEqual(load_code(data_dir), "")

            save_code(data_dir, STARTER_CODE)
            self.assertEqual(load_code(data_dir), STARTER_CODE)


if __name__ == "__main__":
    unittest.main()
