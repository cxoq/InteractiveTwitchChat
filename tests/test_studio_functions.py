"""User-defined functions in both editors, plus partial rule application."""

from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from itc.actions import ActionContext
from itc.studio.compiler import ProgramCompiler
from itc.studio.dsl import compile_dsl
from itc.studio.runtime import StudioRuntime


def _bot():
    return SimpleNamespace(
        config=SimpleNamespace(commands=SimpleNamespace(
            prefix="!", admin_users=[], allow_mods=True)),
        vars={},
        dicts=None,
        channel="test",
        sent=[],
    )


def _message(text="hi", user="viewer"):
    return SimpleNamespace(
        user_login=user, display_name=user.capitalize(),
        content=text, user_id="1", roles=[],
    )


def _run(program, message):
    bot = _bot()
    sent = []

    async def send(text):
        sent.append(text)

    bot.send = send
    ctx = ActionContext(bot=bot, message=message)
    asyncio.run(program.rules[0].action.run(ctx))
    return sent


class DslFunctionTest(unittest.TestCase):

    def test_function_is_called_with_rendered_arguments(self):
        program = compile_dsl(_bot(), (
            'function greet with message, name\n'
            '    reply "{message}, {name}!"\n'
            '\n'
            'when message contains "hi"\n'
            '    call greet with "Hello", "{name}"\n'
        ))
        self.assertFalse(program.has_errors)
        self.assertEqual(len(program.rules), 1)
        sent = _run(program, _message())
        self.assertEqual(sent, ["@viewer Hello, Viewer!"])

    def test_forward_reference_and_parentheses_syntax(self):
        program = compile_dsl(_bot(), (
            'when command "!greet"\n'
            '    call hello("there")\n'
            '\n'
            'function hello(text)\n'
            '    say "Hi {text}"\n'
        ))
        self.assertFalse(program.has_errors)
        self.assertEqual(_run(program, _message("!greet")), ["Hi there"])

    def test_wrong_argument_count_is_reported_but_rules_survive(self):
        program = compile_dsl(_bot(), (
            'function greet(name)\n'
            '    say "Hi {name}"\n'
            '\n'
            'when message contains "a"\n'
            '    call greet with "one", "two"\n'
            '\n'
            'when message contains "b"\n'
            '    say "still valid"\n'
        ))
        self.assertTrue(program.has_errors)
        self.assertEqual([rule.name for rule in program.rules],
                         ['message contains "b"'])

    def test_unknown_function_is_reported(self):
        program = compile_dsl(_bot(), (
            'when message contains "a"\n'
            '    call missing\n'
        ))
        self.assertTrue(any(i.code == "dsl_unknown_function"
                            for i in program.issues))


class BlockFunctionTest(unittest.TestCase):

    def _workspace(self):
        return {"blocks": {"languageVersion": 0, "blocks": [
            {"type": "itc_function", "id": "f1",
             "fields": {"NAME": "greet", "PARAMS": "message, name"},
             "inputs": {"DO": {"block": {
                 "type": "act_reply", "id": "a1",
                 "fields": {"TEXT": "{message}, {name}!"}}}}},
            {"type": "itc_rule", "id": "r1",
             "fields": {"NAME": "hello"},
             "inputs": {
                 "CONDITION": {"block": {
                     "type": "cond_command", "id": "c1",
                     "fields": {"COMMAND": "!hi", "WHO": "everyone"}}},
                 "DO": {"block": {
                     "type": "act_call_function", "id": "call1",
                     "fields": {"FUNC": "greet",
                                "ARGS": "Hello, {name}"}}},
             }},
        ]}}

    def test_function_and_call_compile(self):
        program = ProgramCompiler(_bot()).compile(self._workspace())
        self.assertFalse(program.has_errors,
                         [issue.message for issue in program.issues])
        self.assertEqual(len(program.rules), 1)
        self.assertEqual(_run(program, _message("!hi")),
                         ["@viewer Hello, Viewer!"])

    def test_unknown_call_keeps_other_rules(self):
        workspace = self._workspace()
        workspace["blocks"]["blocks"][1]["inputs"]["DO"]["block"]["fields"] = {
            "FUNC": "nope", "ARGS": ""}
        workspace["blocks"]["blocks"].append({
            "type": "itc_rule", "id": "r2", "fields": {"NAME": "safe"},
            "inputs": {"DO": {"block": {
                "type": "act_send_chat", "id": "a2",
                "fields": {"TEXT": "ok"}}}},
        })
        program = ProgramCompiler(_bot()).compile(workspace)
        self.assertTrue(program.has_errors)
        self.assertEqual([rule.name for rule in program.rules], ["safe"])


class _FakeRules:
    def __init__(self):
        self.rules = []

    def replace(self, rules):
        self.rules = list(rules)


class PartialApplyTest(unittest.TestCase):

    def test_errors_apply_valid_rules_and_remove_deleted_ones(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StudioRuntime(Path(tmp))
            try:
                runtime.session = SimpleNamespace(
                    running=True,
                    bot=SimpleNamespace(rules=_FakeRules()),
                )
                compiled = compile_dsl(_bot(), (
                    'when message contains "a"\n'
                    '    say "valid"\n'
                    '\n'
                    'when message contains "b"\n'
                    '    call missing\n'
                ))
                self.assertTrue(compiled.has_errors)
                self.assertTrue(runtime._apply_compiled(compiled))
                applied = runtime.session.bot.rules.rules
                self.assertEqual(len(applied), 1)

                # Saving an empty/broken program must clear the old rule
                # instead of leaving it visible on the dashboard.
                empty = compile_dsl(_bot(), "not a rule\n")
                runtime._apply_compiled(empty)
                self.assertEqual(runtime.session.bot.rules.rules, [])
            finally:
                runtime.profile_store.close()


class ProgramModeTest(unittest.TestCase):

    def test_writing_the_code_preview_back_keeps_code_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StudioRuntime(Path(tmp))
            try:
                source = (
                    'when command "alpha"\n'
                    '    reply "alpha"\n'
                    '\n'
                    'when command "beta"\n'
                    '    reply "beta"\n'
                )
                saved = asyncio.run(runtime.save_code_source(source))
                self.assertEqual(saved["ruleCount"], 2)
                preview = runtime.get_program()["workspace"]

                # Opening the Editor and letting a stray change event write
                # the unchanged preview must not replace the Code program.
                result = asyncio.run(runtime.save_program_workspace(
                    {"workspace": preview}
                ))
                self.assertEqual(result["mode"], "dsl")
                self.assertEqual(result["ruleCount"], 2)
                self.assertEqual(runtime.program_mode, "dsl")
                self.assertEqual([row["name"] for row in runtime._rule_rows()],
                                 ["command alpha", "command beta"])
            finally:
                runtime.profile_store.close()


if __name__ == "__main__":
    unittest.main()
