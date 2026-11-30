"""Overlay canvas events and the matching actions/blocks."""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from itc.actions import ActionContext
from itc.events import ChatMessage
from itc.overlay import OverlayServer
from itc.studio.dsl import compile_dsl
from itc.studio.extras import CanvasClearAction, CanvasDrawAction


class _Bot:
    channel = "test"

    def __init__(self) -> None:
        self.sent: list[tuple[str, dict]] = []

        class Overlay:
            def __init__(self, outer):
                self.outer = outer

            async def canvas(self, op, **fields):
                self.outer.sent.append((op, fields))

            async def canvas_clear(self):
                self.outer.sent.append(("clear", {}))

        self.overlay = Overlay(self)


def _ctx(bot) -> ActionContext:
    return ActionContext(
        bot=bot,
        message=ChatMessage(channel="test", user_login="ada", content="hi"),
    )


class CanvasActionTest(unittest.IsolatedAsyncioTestCase):

    async def test_pixel_renders_placeholders(self):
        bot = _Bot()
        action = CanvasDrawAction("pixel", "#ff0000", x="10", y="{count}",
                                  size="8")
        await action.run(_ctx(bot))
        op, fields = bot.sent[0]
        self.assertEqual(op, "pixel")
        self.assertEqual(fields["x"], "10")
        self.assertEqual(fields["color"], "#ff0000")
        self.assertEqual(fields["size"], "8")

    async def test_clear(self):
        bot = _Bot()
        await CanvasClearAction().run(_ctx(bot))
        self.assertEqual(bot.sent, [("clear", {})])


class OverlayCanvasServerTest(unittest.IsolatedAsyncioTestCase):

    def _server(self):
        config = SimpleNamespace(overlay=SimpleNamespace(
            host="127.0.0.1", port=0, token="", volume=1.0))
        return OverlayServer(config, assets_dir=".", media_dir=".")

    async def test_canvas_event_shape(self):
        server = self._server()
        received = []

        class Queue:
            def put_nowait(self, item):
                received.append(item)

        server._clients.add(Queue())
        await server.canvas("rect", x="1", y="2", width="3", height="4",
                            color="#fff")
        self.assertEqual(received[0]["type"], "canvas")
        self.assertEqual(received[0]["op"], "rect")
        self.assertEqual(received[0]["width"], "3")

    async def test_canvas_clear(self):
        server = self._server()
        received = []

        class Queue:
            def put_nowait(self, item):
                received.append(item)

        server._clients.add(Queue())
        await server.canvas_clear()
        self.assertEqual(received[0], {"type": "canvas", "op": "clear"})


class CanvasDslTest(unittest.TestCase):

    def _bot(self):
        return SimpleNamespace(config=SimpleNamespace(commands=SimpleNamespace(
            prefix="!", admin_users=[], allow_mods=True)))

    def test_clear_canvas(self):
        program = compile_dsl(
            self._bot(), 'when message contains "wipe"\n    clear canvas\n')
        self.assertFalse(program.has_errors)
        self.assertIsInstance(program.rules[0].action, CanvasClearAction)


if __name__ == "__main__":
    unittest.main()
