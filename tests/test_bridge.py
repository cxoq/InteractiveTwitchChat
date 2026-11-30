"""Game bridge: local WebSocket events, commands and rule routing."""

from __future__ import annotations

import asyncio
import json
import unittest
from types import SimpleNamespace

from itc.actions import Action, ActionContext
from itc.bridges import BridgeError, BridgeEvent, BridgeServer
from itc.events import ChatMessage, EventBus
from itc.rules import RuleBook
from itc.studio.dsl import compile_dsl
from itc.studio.extras import EventGameTrigger, GameCommandAction, parse_bridge_args


class _RecordingAction(Action):
    name = "recording"

    def __init__(self) -> None:
        self.messages: list[ChatMessage] = []

    async def run(self, ctx: ActionContext) -> None:
        self.messages.append(ctx.message)


class _RuleBot:
    """Minimal bot: feed_event builds a message and dispatches the rule book."""

    channel = "test"
    vars: dict = {}

    def __init__(self) -> None:
        self.events = EventBus()
        self.rules = RuleBook(self)

    async def feed_event(self, source, name, *, user="", value=None,
                         data=None) -> list:
        message = ChatMessage(
            channel=self.channel,
            user_login=(user or source).lower(),
            display_name=user or source,
            content="" if value is None else str(value),
            source=source,
            event_name=name,
            event_value=value,
            event_data=dict(data or {}),
        )
        return await self.rules.dispatch(message)


class _FakeWS:
    def __init__(self) -> None:
        self.sent: list[dict] = []

    async def send_json(self, payload: dict) -> None:
        self.sent.append(payload)


def _config(**overrides):
    data = {"enabled": True, "host": "127.0.0.1", "port": 0,
            "token": "test-token", "command_timeout": 0.2}
    data.update(overrides)
    return SimpleNamespace(**data)


class BridgeEventTest(unittest.IsolatedAsyncioTestCase):

    async def test_event_routes_to_a_rule(self):
        bot = _RuleBot()
        action = _RecordingAction()
        bot.rules.add(EventGameTrigger("snake_died", "erenb"), action)
        bridge = BridgeServer(bot, _config())
        bridge._clients.add(_FakeWS())

        await bridge.handle_text(json.dumps({
            "type": "event", "name": "snake_died", "user": "erenb",
            "value": 12, "data": {"score": 12},
        }))

        self.assertEqual(len(action.messages), 1)
        message = action.messages[0]
        self.assertEqual(message.source, "game")
        self.assertEqual(message.event_name, "snake_died")
        self.assertEqual(message.event_value, 12)
        self.assertEqual(message.event_data, {"score": 12})
        self.assertEqual(bridge.events_received, 1)

    async def test_event_name_and_user_filter(self):
        bot = _RuleBot()
        action = _RecordingAction()
        bot.rules.add(EventGameTrigger("jump", "alice"), action)
        bridge = BridgeServer(bot, _config())

        await bridge.handle_text(json.dumps(
            {"type": "event", "name": "jump", "user": "bob"}))
        await bridge.handle_text(json.dumps(
            {"type": "event", "name": "run", "user": "alice"}))
        self.assertEqual(action.messages, [])

        await bridge.handle_text(json.dumps(
            {"type": "event", "name": "jump", "user": "alice"}))
        self.assertEqual(len(action.messages), 1)

    async def test_python_callback_receives_event(self):
        bot = _RuleBot()
        bridge = BridgeServer(bot, _config())
        seen: list[BridgeEvent] = []
        bridge.on("tick", lambda event: seen.append(event))

        bridge._clients.add(_FakeWS())
        await bridge.handle_text(json.dumps(
            {"type": "event", "name": "tick", "value": 3}))

        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0].value, 3)


class BridgeCommandTest(unittest.IsolatedAsyncioTestCase):

    async def test_command_round_trip(self):
        bot = _RuleBot()
        bridge = BridgeServer(bot, _config())
        ws = _FakeWS()
        bridge._clients.add(ws)

        async def on_ping(args):
            await bridge.send("pong", echoed=args.get("n", 0))

        bridge.on_command("ping", on_ping)
        await bridge.handle_text(json.dumps({
            "type": "command", "name": "ping", "args": {"n": 7},
        }))

        self.assertEqual(ws.sent[-1]["type"], "command")
        self.assertEqual(ws.sent[-1]["name"], "pong")
        self.assertEqual(ws.sent[-1]["args"], {"echoed": 7})
        self.assertEqual(bridge.commands_sent, 1)

    async def test_request_times_out_with_bridge_error(self):
        bot = _RuleBot()
        bridge = BridgeServer(bot, _config(command_timeout=0.01))
        bridge._clients.add(_FakeWS())

        with self.assertRaises(BridgeError):
            await bridge.request("move", {"dx": 1})

    async def test_request_resolves_from_reply(self):
        bot = _RuleBot()
        bridge = BridgeServer(bot, _config(command_timeout=1))
        ws = _FakeWS()
        bridge._clients.add(ws)

        async def reply_soon():
            await asyncio.sleep(0.01)
            request_id = ws.sent[0]["id"]
            await bridge.handle_text(json.dumps({
                "type": "reply", "id": request_id, "ok": True, "data": {"x": 2},
            }))

        task = asyncio.create_task(reply_soon())
        result = await bridge.request("move", {"dx": 1})
        await task

        self.assertTrue(result["ok"])
        self.assertEqual(result["data"], {"x": 2})

    async def test_request_without_client_raises(self):
        bridge = BridgeServer(_RuleBot(), _config())
        with self.assertRaises(BridgeError):
            await bridge.request("move")


class BridgeArgsTest(unittest.TestCase):

    def test_json_object(self):
        self.assertEqual(parse_bridge_args('{"dx": 1, "ok": true}'),
                         {"dx": 1, "ok": True})

    def test_key_value_pairs(self):
        self.assertEqual(parse_bridge_args("dx=1, name=bob"),
                         {"dx": 1, "name": "bob"})

    def test_plain_text(self):
        self.assertEqual(parse_bridge_args("hello world"),
                         {"text": "hello world"})


class BridgeDslTest(unittest.TestCase):

    def test_game_keywords_compile(self):
        bot = SimpleNamespace(config=SimpleNamespace(commands=SimpleNamespace(
            prefix="!", admin_users=[], allow_mods=True)))
        program = compile_dsl(
            bot,
            'when game event "snake_died"\n'
            '    send game "restart" with "{\\"mode\\": \\"fast\\"}"\n')

        self.assertFalse(program.has_errors,
                         [i.message for i in program.errors])
        rule = program.rules[0]
        self.assertIsInstance(rule.trigger, EventGameTrigger)
        self.assertIsInstance(rule.action, GameCommandAction)
        self.assertEqual(rule.action.command, "restart")


if __name__ == "__main__":
    unittest.main()
