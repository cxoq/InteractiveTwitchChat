"""EventSub payload parsing, viewer triggers and the new DSL keywords."""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from itc.events import ChatMessage, EventBus
from itc.rules import RuleBook
from itc.studio.dsl import compile_dsl
from itc.studio.extras import TwitchEventTrigger, ViewerCountTrigger
from itc.twitch_events import EventSubClient, parse_notification


def _notification(kind: str, event: dict) -> dict:
    return {
        "metadata": {"message_type": "notification",
                     "subscription_type": kind},
        "subscription": {"type": kind, "version": "1"},
        "payload": {"event": event},
    }


class ParseNotificationTest(unittest.TestCase):

    def test_follow(self):
        parsed = parse_notification(_notification("channel.follow", {
            "user_name": "Ada", "user_login": "ada",
        }))
        self.assertEqual(parsed["name"], "follow")
        self.assertEqual(parsed["user"], "Ada")
        self.assertEqual(parsed["value"], 0)

    def test_subscribe_tier(self):
        parsed = parse_notification(_notification("channel.subscribe", {
            "user_name": "Ada", "user_login": "ada", "tier": "2000",
            "is_gift": False,
        }))
        self.assertEqual(parsed["name"], "subscribe")
        self.assertEqual(parsed["value"], 2000)

    def test_cheer_bits(self):
        parsed = parse_notification(_notification("channel.cheer", {
            "user_name": "Ada", "user_login": "ada", "bits": 250,
        }))
        self.assertEqual(parsed["name"], "cheer")
        self.assertEqual(parsed["value"], 250)

    def test_raid_uses_from_broadcaster(self):
        parsed = parse_notification(_notification("channel.raid", {
            "from_broadcaster_user_name": "Streamer",
            "from_broadcaster_user_login": "streamer",
            "viewers": 42,
        }))
        self.assertEqual(parsed["name"], "raid")
        self.assertEqual(parsed["user"], "Streamer")
        self.assertEqual(parsed["value"], 42)

    def test_stream_online_and_offline(self):
        online = parse_notification(_notification("stream.online", {
            "started_at": "2026-01-01T00:00:00Z",
        }))
        self.assertEqual(online["name"], "online")
        self.assertIsNone(online["value"])
        offline = parse_notification(_notification("stream.offline", {}))
        self.assertEqual(offline["name"], "offline")

    def test_unknown_type_returns_none(self):
        self.assertIsNone(parse_notification(_notification(
            "channel.ban", {"user_name": "x"})))


class TriggerTest(unittest.IsolatedAsyncioTestCase):

    async def test_viewer_count_operators(self):
        bot = SimpleNamespace(vars={"viewer_count": 25})
        message = ChatMessage(channel="c", user_login="a", content="hi")
        self.assertTrue(await ViewerCountTrigger(bot, ">=", 20).check(message))
        self.assertFalse(await ViewerCountTrigger(bot, ">", 25).check(message))
        self.assertTrue(await ViewerCountTrigger(bot, "=", 25).check(message))
        self.assertTrue(await ViewerCountTrigger(bot, "<=", 25).check(message))
        self.assertFalse(await ViewerCountTrigger(bot, "!=", 25).check(message))

    async def test_viewer_count_missing_is_false(self):
        bot = SimpleNamespace(vars={})
        message = ChatMessage(channel="c", user_login="a", content="hi")
        self.assertFalse(await ViewerCountTrigger(bot, ">=", 0).check(message))

    async def test_twitch_event_matches_source_and_kind(self):
        trigger = TwitchEventTrigger("raid", 10)
        raid = ChatMessage(channel="c", user_login="x", content="50",
                           source="twitch", event_name="raid",
                           event_value=50)
        small = ChatMessage(channel="c", user_login="x", content="5",
                            source="twitch", event_name="raid",
                            event_value=5)
        chat = ChatMessage(channel="c", user_login="x", content="raid")
        self.assertTrue(await trigger.check(raid))
        self.assertFalse(await trigger.check(small))
        self.assertFalse(await trigger.check(chat))

    async def test_twitch_event_without_minimum(self):
        trigger = TwitchEventTrigger("subscribe")
        message = ChatMessage(channel="c", user_login="x", content="",
                              source="twitch", event_name="subscribe",
                              event_value=1000)
        self.assertTrue(await trigger.check(message))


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
            channel=self.channel, user_login=(user or source).lower(),
            display_name=user or source, content=str(value or ""),
            source=source, event_name=name, event_value=value,
            event_data=dict(data or {}),
        )
        return await self.rules.dispatch(message)


class _Recorder:
    name = "recorder"

    def __init__(self) -> None:
        self.seen: list[ChatMessage] = []

    async def run(self, ctx) -> None:
        self.seen.append(ctx.message)


class _Config:
    enabled = True
    viewer_poll_seconds = 60.0


class NotificationRoutingTest(unittest.IsolatedAsyncioTestCase):

    async def test_notification_reaches_rule(self):
        bot = _Bot()
        recorder = _Recorder()
        bot.rules.add(TwitchEventTrigger("cheer", 100), recorder)
        client = EventSubClient(bot, api=None, config=_Config())

        await client._handle_notification(_notification("channel.cheer", {
            "user_name": "Ada", "user_login": "ada", "bits": 150,
        }))

        self.assertEqual(len(recorder.seen), 1)
        self.assertEqual(recorder.seen[0].source, "twitch")
        self.assertEqual(recorder.seen[0].event_name, "cheer")
        self.assertEqual(bot.fed[0][:2], ("twitch", "cheer"))

    async def test_offline_resets_viewers(self):
        bot = _Bot()
        bot.vars = {"live": True, "viewer_count": 12}
        client = EventSubClient(bot, api=None, config=_Config())

        await client._handle_notification(_notification("stream.offline", {}))

        self.assertFalse(bot.vars["live"])
        self.assertEqual(bot.vars["viewer_count"], 0)

    async def test_disabled_client_does_not_start(self):
        bot = _Bot()
        client = EventSubClient(bot, api=None,
                                config=SimpleNamespace(enabled=False))
        self.assertFalse(await client.start())


class TwitchDslTest(unittest.TestCase):

    def _bot(self):
        return SimpleNamespace(config=SimpleNamespace(commands=SimpleNamespace(
            prefix="!", admin_users=[], allow_mods=True)))

    def _compile(self, condition: str):
        source = f'when {condition}\n    say "ok"\n'
        program = compile_dsl(self._bot(), source)
        self.assertFalse(program.has_errors,
                         [i.message for i in program.errors])
        return program.rules[0].trigger

    def test_viewers_at_least(self):
        trigger = self._compile("viewers at least 10")
        self.assertIsInstance(trigger, ViewerCountTrigger)
        self.assertEqual((trigger.operator, trigger.count), (">=", 10))

    def test_viewers_more_than(self):
        trigger = self._compile("viewers more than 5")
        self.assertEqual((trigger.operator, trigger.count), (">", 5))

    def test_someone_subscribes(self):
        trigger = self._compile("someone subscribes")
        self.assertIsInstance(trigger, TwitchEventTrigger)
        self.assertEqual(trigger.kind, "subscribe")

    def test_raid_arrives_with_minimum(self):
        trigger = self._compile("a raid arrives with at least 50 viewers")
        self.assertEqual(trigger.kind, "raid")
        self.assertEqual(trigger.min_value, 50)

    def test_raid_arrives_any_size(self):
        trigger = self._compile("a raid arrives")
        self.assertEqual(trigger.min_value, 0)

    def test_someone_cheers_with_bits(self):
        trigger = self._compile("someone cheers at least 100 bits")
        self.assertEqual(trigger.kind, "cheer")
        self.assertEqual(trigger.min_value, 100)


if __name__ == "__main__":
    unittest.main()
