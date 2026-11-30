"""AI settings, provider wire shapes, triggers and DSL keywords."""

from __future__ import annotations

import os
import unittest
from types import SimpleNamespace
from unittest import mock

from itc.ai import (
    AIError,
    AISettings,
    build_request,
    extract_text,
)
from itc.actions import ActionContext
from itc.events import ChatMessage
from itc.studio.dsl import compile_dsl
from itc.studio.extras import AIGenerateAction, AIJudgeTrigger


def _message(text: str, user: str = "ada") -> ChatMessage:
    return ChatMessage(channel="test", user_login=user, content=text)


class SettingsTest(unittest.TestCase):

    def test_auto_detects_anthropic_key(self):
        settings = AISettings(provider="auto", api_key="sk-ant-xyz")
        self.assertEqual(settings.resolve_provider(), "anthropic")

    def test_auto_detects_other_key_as_openai(self):
        settings = AISettings(provider="auto", api_key="sk-xyz")
        self.assertEqual(settings.resolve_provider(), "openai")

    def test_auto_without_keys_uses_ollama(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            settings = AISettings(provider="auto")
            self.assertEqual(settings.resolve_provider(), "ollama")
            self.assertEqual(settings.resolved_base_url(),
                             "http://127.0.0.1:11434")

    def test_env_keys_are_used(self):
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "sk-ant-env"},
                             clear=True):
            settings = AISettings(provider="anthropic")
            self.assertEqual(settings.resolved_key(), "sk-ant-env")
            self.assertTrue(settings.describe()["has_key"])
            self.assertNotIn("sk-ant-env", str(settings.describe()))

    def test_default_models(self):
        self.assertEqual(
            AISettings(provider="anthropic").resolved_model(),
            "claude-opus-5-5")
        self.assertEqual(AISettings(provider="ollama").resolved_model(),
                         "llama3.2")

    def test_from_dict_validates_provider(self):
        settings = AISettings.from_dict({"provider": "nope", "max_tokens": "9"})
        self.assertEqual(settings.provider, "auto")
        self.assertEqual(settings.max_tokens, 9)


class RequestShapeTest(unittest.TestCase):

    def test_anthropic(self):
        url, headers, payload = build_request(
            "anthropic", "claude-opus-5-5", "hi", system="be brief",
            max_tokens=20, api_key="sk-ant-x",
            base_url="https://api.anthropic.com/v1")
        self.assertEqual(url, "https://api.anthropic.com/v1/messages")
        self.assertEqual(headers["x-api-key"], "sk-ant-x")
        self.assertEqual(headers["anthropic-version"], "2023-06-01")
        self.assertEqual(payload["system"], "be brief")
        self.assertEqual(payload["messages"],
                         [{"role": "user", "content": "hi"}])

    def test_openai(self):
        url, headers, payload = build_request(
            "openai", "gpt-4o-mini", "hi", system="be brief",
            api_key="sk-x", base_url="https://api.openai.com/v1/")
        self.assertEqual(url, "https://api.openai.com/v1/chat/completions")
        self.assertEqual(headers["authorization"], "Bearer sk-x")
        self.assertEqual(payload["messages"][0]["role"], "system")

    def test_ollama(self):
        url, headers, payload = build_request(
            "ollama", "llama3.2", "hi", max_tokens=30,
            base_url="http://127.0.0.1:11434")
        self.assertEqual(url, "http://127.0.0.1:11434/api/generate")
        self.assertFalse(payload["stream"])
        self.assertEqual(payload["options"]["num_predict"], 30)
        self.assertNotIn("authorization", headers)


class ExtractTextTest(unittest.TestCase):

    def test_anthropic_joins_text_blocks(self):
        data = {"content": [
            {"type": "thinking", "thinking": "hmm"},
            {"type": "text", "text": "hello "},
            {"type": "text", "text": "there"},
        ]}
        self.assertEqual(extract_text("anthropic", data), "hello there")

    def test_openai(self):
        data = {"choices": [{"message": {"content": " hi "}}]}
        self.assertEqual(extract_text("openai", data), "hi")

    def test_ollama(self):
        self.assertEqual(extract_text("ollama", {"response": " ok "}), "ok")

    def test_bad_shape_raises(self):
        with self.assertRaises(AIError):
            extract_text("openai", {})
        with self.assertRaises(AIError):
            extract_text("ollama", {"response": ""})


class AITriggerTest(unittest.IsolatedAsyncioTestCase):

    async def test_disabled_ai_never_fires(self):
        bot = SimpleNamespace(ai_enabled=False, ai=None)
        trigger = AIJudgeTrigger(bot, "Is this nice?")
        self.assertFalse(await trigger.check(_message("hello")))

    async def test_judge_reads_first_word(self):
        class Client:
            async def generate(self, prompt, **kwargs):
                self.prompt = prompt
                return "Yes, that sounds friendly."

        client = Client()
        bot = SimpleNamespace(ai_enabled=True, ai=client)
        trigger = AIJudgeTrigger(bot, "Is {name} friendly?")
        self.assertTrue(await trigger.check(_message("hi", "ada")))
        self.assertIn("ada", client.prompt)

    async def test_judge_no(self):
        class Client:
            async def generate(self, prompt, **kwargs):
                return "no"

        bot = SimpleNamespace(ai_enabled=True, ai=Client())
        trigger = AIJudgeTrigger(bot, "Is this nice?", "yes")
        self.assertFalse(await trigger.check(_message("hello")))

    async def test_judge_swallows_errors(self):
        class Client:
            async def generate(self, prompt, **kwargs):
                raise AIError("offline")

        bot = SimpleNamespace(ai_enabled=True, ai=Client())
        trigger = AIJudgeTrigger(bot, "Is this nice?")
        self.assertFalse(await trigger.check(_message("hello")))

    async def test_generate_action_saves_answer(self):
        class Client:
            async def generate(self, prompt, system=""):
                return f"answer to {prompt}"

        bot = SimpleNamespace(ai_enabled=True, ai=Client(), vars={},
                              channel="test")
        action = AIGenerateAction(bot, "hello {name}", save_to="reply")
        ctx = ActionContext(bot=bot, message=_message("hi", "ada"))
        await action.run(ctx)
        self.assertEqual(bot.vars["reply"], "answer to hello ada")

    async def test_generate_action_disabled_saves_nothing(self):
        bot = SimpleNamespace(ai_enabled=False, ai=None, vars={})
        action = AIGenerateAction(bot, "hello", save_to="reply")
        await action.run(ActionContext(bot=bot, message=_message("hi")))
        self.assertNotIn("reply", bot.vars)


class AIDslTest(unittest.TestCase):

    def _bot(self, ai_enabled: bool = True):
        return SimpleNamespace(
            ai_enabled=ai_enabled, ai=None, vars={},
            config=SimpleNamespace(commands=SimpleNamespace(
                prefix="!", admin_users=[], allow_mods=True)))

    def _compile(self, source: str):
        program = compile_dsl(self._bot(), source)
        self.assertFalse(program.has_errors,
                         [i.message for i in program.errors])
        return program

    def test_ask_ai_action(self):
        program = self._compile(
            'when message contains "hi"\n'
            '    ask ai "Write a welcome for {name}" saving result in "reply"\n')
        action = program.rules[0].action
        self.assertIsInstance(action, AIGenerateAction)
        self.assertEqual(action.save_to, "reply")

    def test_ask_ai_with_system(self):
        program = self._compile(
            'when message contains "hi"\n'
            '    ask ai "Say hi" with system "Be brief" saving result in "x"\n')
        action = program.rules[0].action
        self.assertEqual(action.system, "Be brief")
        self.assertEqual(action.save_to, "x")

    def test_ai_judges_condition(self):
        program = self._compile(
            'when ai judges "Is this friendly?"\n    say "nice"\n')
        trigger = program.rules[0].trigger
        self.assertIsInstance(trigger, AIJudgeTrigger)
        self.assertEqual(trigger.expected, "yes")

    def test_ai_says_no_condition(self):
        program = self._compile(
            'when ai says no to "Is this spam?"\n    say "stop"\n')
        trigger = program.rules[0].trigger
        self.assertEqual(trigger.expected, "no")
        self.assertEqual(trigger.prompt, "is this spam?")

    def test_ai_judges_with_custom_options(self):
        program = self._compile(
            'when ai judges "How does this sound?" is "friendly" '
            'from "friendly, rude, threat"\n    say "nice"\n')
        trigger = program.rules[0].trigger
        self.assertEqual(trigger.expected, "friendly")
        self.assertEqual(trigger.options, ["friendly", "rude", "threat"])

    def test_ai_rule_without_ai_is_invalid(self):
        program = compile_dsl(
            self._bot(ai_enabled=False),
            'when ai judges "Is this friendly?"\n    say "nice"\n')
        self.assertTrue(program.has_errors)
        self.assertIn("dsl_ai_not_configured",
                      [issue.code for issue in program.errors])

    def test_ask_ai_without_ai_is_invalid(self):
        program = compile_dsl(
            self._bot(ai_enabled=False),
            'when message contains "hi"\n'
            '    ask ai "Say hi" saving result in "x"\n')
        self.assertTrue(program.has_errors)
        self.assertIn("dsl_ai_not_configured",
                      [issue.code for issue in program.errors])


if __name__ == "__main__":
    unittest.main()
