"""Tests for triggers, rules, IRC parsing and config helpers.

Run with:  python -m unittest discover -s tests -v
"""

from __future__ import annotations

import asyncio
import unittest

from itc.actions import Action, ActionContext
from itc.events import ChatMessage
from itc.rules import RuleBook
from itc.triggers import (
    AllTrigger,
    AnyTrigger,
    BurstTrigger,
    CooldownTrigger,
    EveryNthMessage,
    IntervalTrigger,
    KeywordTrigger,
    NotTrigger,
    NthMessage,
    RandomChanceTrigger,
    UserTrigger,
)
from itc.utils import expand_env, parse_irc_line, parse_tags


def msg(content: str, user: str = "pixelpete", **kwargs) -> ChatMessage:
    return ChatMessage(channel="test", user_login=user, content=content, **kwargs)


class DummyAction(Action):
    name = "DummyAction"

    def __init__(self) -> None:
        self.contexts: list[ActionContext] = []

    async def run(self, ctx: ActionContext) -> None:
        self.contexts.append(ctx)


class KeywordTests(unittest.IsolatedAsyncioTestCase):
    async def test_case_insensitive_substring(self) -> None:
        trigger = KeywordTrigger("!dance")
        self.assertTrue(await trigger.check(msg("hey !DANCE now")))
        self.assertFalse(await trigger.check(msg("dancing")))

    async def test_whole_word(self) -> None:
        trigger = KeywordTrigger("hype", whole_word=True)
        self.assertTrue(await trigger.check(msg("HYPE!")))
        self.assertFalse(await trigger.check(msg("hyped")))

    async def test_regex(self) -> None:
        trigger = KeywordTrigger(r"^!clip \w+$", regex=True)
        self.assertTrue(await trigger.check(msg("!clip funny")))
        self.assertFalse(await trigger.check(msg("!clip")))

    async def test_user_filter(self) -> None:
        trigger = KeywordTrigger("hi", users=["Alice"])
        self.assertTrue(await trigger.check(msg("hi", user="alice")))
        self.assertFalse(await trigger.check(msg("hi", user="bob")))


class CountingTests(unittest.IsolatedAsyncioTestCase):
    async def test_every_nth(self) -> None:
        trigger = EveryNthMessage(3)
        results = [await trigger.check(msg(str(i))) for i in range(1, 8)]
        self.assertEqual(results, [False, False, True, False, False, True, False])
        self.assertEqual(trigger.count, 7)

    async def test_nth_fires_once(self) -> None:
        trigger = NthMessage(2)
        self.assertFalse(await trigger.check(msg("1")))
        self.assertTrue(await trigger.check(msg("2")))
        self.assertFalse(await trigger.check(msg("3")))
        self.assertTrue(trigger.fired)


class CompositeTests(unittest.IsolatedAsyncioTestCase):
    async def test_cooldown(self) -> None:
        trigger = CooldownTrigger(KeywordTrigger("go"), seconds=999)
        self.assertTrue(await trigger.check(msg("go")))
        self.assertFalse(await trigger.check(msg("go")))

    async def test_cooldown_zero_always_fires(self) -> None:
        trigger = CooldownTrigger(KeywordTrigger("go"), seconds=0)
        self.assertTrue(await trigger.check(msg("go")))
        self.assertTrue(await trigger.check(msg("go")))

    async def test_burst(self) -> None:
        trigger = BurstTrigger(count=3, seconds=10)
        self.assertFalse(await trigger.check(msg("a")))
        self.assertFalse(await trigger.check(msg("b")))
        self.assertTrue(await trigger.check(msg("c")))
        self.assertFalse(await trigger.check(msg("d")))

    async def test_any_all_not(self) -> None:
        dances = AnyTrigger(KeywordTrigger("dance"), KeywordTrigger("boogie"))
        self.assertTrue(await dances.check(msg("boogie")))
        both = AllTrigger(KeywordTrigger("big"), KeywordTrigger("win"))
        self.assertTrue(await both.check(msg("big win")))
        self.assertFalse(await both.check(msg("big")))
        negated = NotTrigger(KeywordTrigger("spam"))
        self.assertTrue(await negated.check(msg("hello")))

    async def test_interval(self) -> None:
        trigger = IntervalTrigger(seconds=999)
        self.assertTrue(await trigger.check(msg("a")))
        self.assertFalse(await trigger.check(msg("b")))

    async def test_user_trigger_include_mods(self) -> None:
        trigger = UserTrigger(["vip"], include_mods=True)
        self.assertTrue(await trigger.check(msg("hi", user="someone", is_mod=True)))
        self.assertFalse(await trigger.check(msg("hi", user="someone")))

    async def test_random_chance_bounds(self) -> None:
        always = RandomChanceTrigger(1.0)
        never = RandomChanceTrigger(0.0)
        self.assertTrue(await always.check(msg("x")))
        self.assertFalse(await never.check(msg("x")))


class RuleBookTests(unittest.IsolatedAsyncioTestCase):
    async def test_nth_rule_runs_action_with_message(self) -> None:
        action = DummyAction()
        rules = RuleBook()
        rules.nth(2, action, name="second")
        await rules.dispatch(msg("one", user="a"))
        self.assertEqual(action.contexts, [])
        await rules.dispatch(msg("two", user="b"))
        self.assertEqual(len(action.contexts), 1)
        self.assertEqual(action.contexts[0].message.user_login, "b")

    async def test_disabled_rule_does_not_fire(self) -> None:
        action = DummyAction()
        rules = RuleBook()
        rule = rules.keyword("go", action, name="go-rule")
        rule.enabled = False
        await rules.dispatch(msg("go"))
        self.assertEqual(action.contexts, [])

    async def test_ban_the_1000th_message_author(self) -> None:
        action = DummyAction()
        rules = RuleBook()
        rules.nth(1000, action, name="ban-1000th")

        for index in range(1, 1001):
            await rules.dispatch(msg(f"message {index}", user=f"user{index}"))

        self.assertEqual(len(action.contexts), 1)
        self.assertEqual(action.contexts[0].message.user_login, "user1000")
        self.assertEqual(action.contexts[0].render("{count}"), "1000")

    async def test_priority_and_stop(self) -> None:
        order: list[str] = []

        class MarkAction(Action):
            def __init__(self, label: str) -> None:
                self.label = label

            async def run(self, ctx: ActionContext) -> None:
                order.append(self.label)

        rules = RuleBook()
        rules.keyword("go", MarkAction("low"), priority=0)
        rules.keyword("go", MarkAction("high"), priority=10, stop=True)
        await rules.dispatch(msg("go"))
        self.assertEqual(order, ["high"])


class ContextRenderTests(unittest.IsolatedAsyncioTestCase):
    async def test_renders_message_fields(self) -> None:
        trigger = EveryNthMessage(1)
        await trigger.check(msg("hello", user="alice"))
        ctx = ActionContext(bot=None, message=msg("hello", user="alice"),
                            trigger=trigger)  # type: ignore[arg-type]
        self.assertEqual(ctx.render("{name} said {content}"), "alice said hello")
        self.assertEqual(ctx.render("count={count}"), "count=1")
        self.assertEqual(ctx.render("{unknown}"), "{unknown}")
        self.assertEqual(ctx.render("broken {"), "broken {")


class ParsingTests(unittest.TestCase):
    def test_parse_tags_escapes(self) -> None:
        tags = parse_tags(r"display-name=Hello\sWorld;color=#FF0000;mod=1")
        self.assertEqual(tags["display-name"], "Hello World")
        self.assertEqual(tags["color"], "#FF0000")
        self.assertEqual(tags["mod"], "1")

    def test_parse_privmsg(self) -> None:
        line = (
            r"@badge-info=;badges=moderator/1;color=#1E90FF;display-name=Moddy;"
            r"emotes=;id=abc-123;mod=1;room-id=1;subscriber=0;tmi-sent-ts=1700000000000;"
            r"user-id=42 :moddy!moddy@moddy.tmi.twitch.tv PRIVMSG #chan :hello : world"
        )
        parsed = parse_irc_line(line)
        self.assertEqual(parsed["command"], "PRIVMSG")
        self.assertEqual(parsed["params"], ["#chan", "hello : world"])
        message = ChatMessage.from_irc("#chan", parsed["tags"], parsed["prefix"],
                                       parsed["params"][1])
        self.assertEqual(message.user_login, "moddy")
        self.assertTrue(message.is_mod)
        self.assertEqual(message.user_id, "42")
        self.assertEqual(message.content, "hello : world")

    def test_ping(self) -> None:
        parsed = parse_irc_line("PING :tmi.twitch.tv")
        self.assertEqual(parsed["command"], "PING")
        self.assertEqual(parsed["params"], ["tmi.twitch.tv"])

    def test_mod_tag_zero_is_not_a_mod(self) -> None:
        regular = ChatMessage.from_irc("#chan", {"mod": "0"}, "a!a@a", "hi")
        mod = ChatMessage.from_irc("#chan", {"mod": "1"}, "b!b@b", "hi")
        self.assertFalse(regular.is_mod)
        self.assertTrue(mod.is_mod)


class EnvironmentTests(unittest.TestCase):
    def test_expand_env(self) -> None:
        import os

        os.environ["ITC_TEST_VALUE"] = "secret"
        self.assertEqual(expand_env("${ITC_TEST_VALUE}"), "secret")
        self.assertEqual(expand_env("${ITC_MISSING:-fallback}"), "fallback")
        self.assertEqual(expand_env("${ITC_MISSING}"), "")
        self.assertEqual(expand_env(["${ITC_TEST_VALUE}", 3]), ["secret", 3])


if __name__ == "__main__":
    unittest.main()
