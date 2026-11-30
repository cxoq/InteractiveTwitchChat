"""Tests for the Studio's simple English-like rule language."""

from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from itc.actions import ActionContext
from itc.events import ChatMessage
from itc.studio.blockify import program_to_workspace
from itc.studio.config_store import load_code, save_code
from itc.studio.dsl import EXAMPLES, STARTER_CODE, compile_dsl
from itc.studio.extras import (
    CanvasClearAction,
    CanvasDrawAction,
    ChatCommandTrigger,
    ConditionalAction,
    ObsRequestAction,
    PythonCodeAction,
    RandomBranchAction,
    RepeatAction,
    RandomVariableAction,
    RoleTrigger,
    StopMediaAction,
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


def _walk(block):
    yield block
    for value in (block.get("inputs") or {}).values():
        child = (value or {}).get("block")
        if child:
            yield from _walk(child)
    following = (block.get("next") or {}).get("block")
    if following:
        yield from _walk(following)


class BlockifyTest(unittest.TestCase):
    """Every example must turn into real Blockly blocks for the preview."""

    def test_every_example_becomes_blocks(self):
        for name, source in EXAMPLES.items():
            with self.subTest(example=name):
                workspace = program_to_workspace(_compile(source))
                roots = workspace["blocks"]["blocks"]
                self.assertTrue(roots)
                rules = [block for block in roots
                         if block["type"] == "itc_rule"]
                self.assertTrue(rules)
                for rule in rules:
                    self.assertIn("CONDITION", rule["inputs"])
                    self.assertIn("DO", rule["inputs"])

    def test_blocks_are_wired_not_orphaned(self):
        workspace = program_to_workspace(_compile(
            "when message is \"!hello\"\n"
            "    reply \"hi {name}\"\n"
            "    log \"hello\"\n"))
        rule = workspace["blocks"]["blocks"][0]
        do = rule["inputs"]["DO"]["block"]
        self.assertEqual(do["type"], "act_reply")
        self.assertEqual(do["next"]["block"]["type"], "act_log")
        self.assertEqual(rule["inputs"]["CONDITION"]["block"]["type"],
                         "cond_contains")

    def test_function_blocks_come_first_and_calls_keep_names(self):
        workspace = program_to_workspace(_compile(
            "function greet with who\n"
            "    reply \"hello {who}\"\n"
            "\n"
            "when command \"!hi\"\n"
            "    call greet with \"{name}\"\n"))
        roots = workspace["blocks"]["blocks"]
        self.assertEqual(roots[0]["type"], "itc_function")
        self.assertEqual(roots[0]["fields"]["NAME"], "greet")
        calls = [block for root in roots for block in _walk(root)
                 if block["type"] == "act_call_function"]
        self.assertEqual(calls[0]["fields"]["FUNC"], "greet")
        self.assertEqual(calls[0]["fields"]["ARGS"], "{name}")

    def test_poll_extras_and_random_branches(self):
        workspace = program_to_workspace(_compile(
            "when command \"!vote\" for admins\n"
            "    start poll \"Best game?\" with \"A\", \"B\", \"C\" for 60 seconds\n"))
        blocks = list(_walk(workspace["blocks"]["blocks"][0]))
        poll = next(block for block in blocks
                    if block["type"] == "act_poll_start")
        self.assertEqual(poll["fields"]["OPTION2"], "C")
        self.assertEqual(poll["extraState"]["optionCount"], 3)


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

    def test_weighted_random_branches(self):
        program = _compile(
            "when command \"!loot\"\n"
            "    random branch:\n"
            "        70%:\n"
            "            say \"Common item\"\n"
            "        25%:\n"
            "            say \"Rare item\"\n"
            "        5%:\n"
            "            say \"Legendary item!\"\n")
        self.assertFalse(program.has_errors,
                         [issue.message for issue in program.errors])
        action = program.rules[0].action

        self.assertIsInstance(action, RandomBranchAction)
        self.assertEqual([weight for weight, _ in action.branches],
                         [70.0, 25.0, 5.0])

    def test_weighted_random_needs_two_branches(self):
        program = _compile(
            "when always\n"
            "    random branch:\n"
            "        100%:\n"
            "            say \"Only one\"\n")

        self.assertTrue(program.has_errors)
        self.assertEqual(program.errors[0].code, "dsl_bad_block")

    def test_poll_options_and_giveaway(self):
        program = _compile(
            "when command \"!poll\" for admins\n"
            "    start poll \"Pick one?\" with \"A\", \"B\", \"C\" for 60 seconds\n"
            "    start giveaway for 30 seconds keyword \"!join\" with 2 winners\n"
            "    end poll\n")
        self.assertFalse(program.has_errors)
        self.assertEqual(len(program.rules[0].action.actions), 3)

    def test_canvas_draw_and_clear(self):
        program = _compile(
            "when command \"!dot\"\n"
            "    draw rect at 40 50 width 24 height 12 size 4 "
            "color \"#a970ff\"\n"
            "    draw text \"Hi\" at 10 20 size 24\n"
            "    clear canvas\n")
        self.assertFalse(program.has_errors)
        actions = program.rules[0].action.actions
        self.assertIsInstance(actions[0], CanvasDrawAction)
        self.assertEqual(actions[0].x, "40")
        self.assertEqual(actions[0].height, "12")
        self.assertEqual(actions[1].text, "Hi")
        self.assertIsInstance(actions[2], CanvasClearAction)

    def test_obs_request_stop_and_python(self):
        program = _compile(
            "when command \"!obs\" for admins\n"
            "    obs request \"GetSceneList\" with \"{}\"\n"
            "    stop obs\n"
            "    run code \"bot.vars['hello'] = 'world'\"\n")
        self.assertFalse(program.has_errors)
        actions = program.rules[0].action.actions
        self.assertIsInstance(actions[0], ObsRequestAction)
        self.assertEqual(actions[0].request_name, "GetSceneList")
        self.assertIsInstance(actions[1], StopMediaAction)
        self.assertIsInstance(actions[2], PythonCodeAction)

    def test_bad_python_is_reported(self):
        program = _compile("when always\n    run code \"if :\"\n")
        self.assertTrue(program.has_errors)
        self.assertEqual(program.errors[0].code, "dsl_bad_python")

    def test_draw_giveaway_still_works(self):
        program = _compile(
            "when command \"!draw\" for admins\n"
            "    draw giveaway\n")
        from itc.studio.extras import DrawRaffleAction
        self.assertFalse(program.has_errors)
        self.assertIsInstance(program.rules[0].action, DrawRaffleAction)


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


class PrefixBitsRandomTest(unittest.TestCase):

    def test_prefix_placeholder_command_uses_configured_prefix(self):
        bot = _StubBot()
        bot.config.commands.prefix = "?"
        program = compile_dsl(
            bot, 'when command "{prefix}hello"\n    say "hi"\n')

        self.assertFalse(program.has_errors)
        trigger = program.rules[0].trigger
        self.assertIsInstance(trigger, ChatCommandTrigger)
        self.assertEqual(trigger.prefix, "?")
        self.assertEqual(trigger.command, "hello")

    def test_render_prefix_bits_and_amount(self):
        bot = _StubBot()
        message = ChatMessage(
            channel="demo", user_login="alice", content="cheer100",
            tags={"bits": "100"})
        ctx = ActionContext(bot=bot, message=message)

        self.assertEqual(ctx.render("{prefix}hello"), "!hello")
        self.assertEqual(ctx.render("{bits} {amount}"), "100 100")
        self.assertEqual(message.bits, 100)

    def test_random_variable_sets_number_in_range(self):
        bot = _StubBot()
        bot.vars = {}
        program = compile_dsl(
            bot, "when always\n    set variable roll to random 1 6\n")

        self.assertFalse(program.has_errors)
        action = program.rules[0].action
        self.assertIsInstance(action, RandomVariableAction)
        asyncio.run(action.run(ActionContext(bot=bot)))
        self.assertIn(bot.vars["roll"], [1, 2, 3, 4, 5, 6])


class CodeStorageTest(unittest.TestCase):

    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            self.assertEqual(load_code(data_dir), "")

            save_code(data_dir, STARTER_CODE)
            self.assertEqual(load_code(data_dir), STARTER_CODE)


if __name__ == "__main__":
    unittest.main()
