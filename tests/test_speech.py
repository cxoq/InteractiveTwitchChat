"""Speech-to-text routing and the 'when I say' condition."""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from itc.actions import Action, ActionContext
from itc.events import ChatMessage, EventBus
from itc.rules import RuleBook
from itc.speech import SpeechListener, available_engines
from itc.studio.dsl import compile_dsl
from itc.studio.extras import SaidWordTrigger


class _RecordingAction(Action):
    name = "recording"

    def __init__(self) -> None:
        self.messages: list[ChatMessage] = []

    async def run(self, ctx: ActionContext) -> None:
        self.messages.append(ctx.message)


class _Bot:
    channel = "test"
    vars: dict = {}

    def __init__(self) -> None:
        self.events = EventBus()
        self.rules = RuleBook(self)
        self.fed: list[tuple] = []

    async def feed_event(self, source, name, *, user="", value=None,
                         data=None):
        self.fed.append((source, name, user, value))
        message = ChatMessage(
            channel=self.channel, user_login=(user or source),
            display_name=user or source, content=str(value or ""),
            source=source, event_name=name, event_value=value,
        )
        return await self.rules.dispatch(message)


def _config(**overrides):
    data = {"enabled": True, "model": "small", "device": "auto",
            "language": "", "source": "auto", "phrase_time_limit": 8.0}
    data.update(overrides)
    return SimpleNamespace(**data)


class SaidWordTriggerTest(unittest.IsolatedAsyncioTestCase):

    async def test_speech_phrase_matches(self):
        trigger = SaidWordTrigger("jump|hop")
        self.assertTrue(await trigger.check(ChatMessage(
            channel="c", user_login="you", content="please JUMP now",
            source="speech")))
        self.assertTrue(await trigger.check(ChatMessage(
            channel="c", user_login="you", content="hop", source="speech")))
        self.assertFalse(await trigger.check(ChatMessage(
            channel="c", user_login="you", content="jump", source="chat")))

    async def test_listener_push_routes_to_rule(self):
        bot = _Bot()
        action = _RecordingAction()
        bot.rules.add(SaidWordTrigger("hello"), action)
        listener = SpeechListener(bot, _config())

        await listener.push("Hello there streamer")

        self.assertEqual(len(action.messages), 1)
        self.assertEqual(action.messages[0].source, "speech")
        self.assertEqual(action.messages[0].content, "Hello there streamer")
        self.assertEqual(bot.fed[0][0], "speech")

    async def test_empty_phrase_is_ignored(self):
        bot = _Bot()
        listener = SpeechListener(bot, _config())
        self.assertIsNone(await listener.push("   "))
        self.assertEqual(bot.fed, [])

    def test_engines_probe_does_not_raise(self):
        self.assertIsInstance(available_engines(), list)


class SpeechDslTest(unittest.TestCase):

    def test_when_i_say_compiles(self):
        bot = SimpleNamespace(config=SimpleNamespace(commands=SimpleNamespace(
            prefix="!", admin_users=[], allow_mods=True)))
        program = compile_dsl(bot, 'when I say "start"\n    say "Let us go!"\n')
        self.assertFalse(program.has_errors,
                         [i.message for i in program.errors])
        self.assertIsInstance(program.rules[0].trigger, SaidWordTrigger)


if __name__ == "__main__":
    unittest.main()
