"""Tests for command arguments ({args}, {arg1}, ...)."""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from itc.actions import ActionContext, message_arguments


def _bot(prefix: str = "!"):
    return SimpleNamespace(
        config=SimpleNamespace(commands=SimpleNamespace(prefix=prefix)),
        channel="testchannel",
    )


def _message(text: str):
    return SimpleNamespace(
        user_login="testviewer",
        display_name="TestViewer",
        content=text,
    )


class MessageArgumentsTest(unittest.TestCase):

    def test_words_after_the_command(self):
        values = message_arguments("!buy 3 hats", _bot())
        self.assertEqual(values["args"], "3 hats")
        self.assertEqual(values["arguments"], "3 hats")
        self.assertEqual(values["arg1"], "3")
        self.assertEqual(values["arg2"], "hats")
        self.assertEqual(values["arg_count"], 2)

    def test_command_without_arguments(self):
        values = message_arguments("!daily", _bot())
        self.assertEqual(values["args"], "")
        self.assertEqual(values["arg_count"], 0)
        self.assertNotIn("arg1", values)

    def test_plain_message_keeps_all_words(self):
        values = message_arguments("hello there chat", _bot())
        self.assertEqual(values["args"], "hello there chat")
        self.assertEqual(values["arg_count"], 3)

    def test_custom_prefix_and_extra_whitespace(self):
        values = message_arguments("?duel   ada  bob", _bot("?"))
        self.assertEqual(values["args"], "ada  bob")
        self.assertEqual(values["arg1"], "ada")
        self.assertEqual(values["arg2"], "bob")

    def test_only_the_first_twenty_arguments_are_exposed(self):
        words = " ".join(f"w{i}" for i in range(1, 26))
        values = message_arguments(f"!run {words}", _bot())
        self.assertEqual(values["arg20"], "w20")
        self.assertNotIn("arg21", values)
        self.assertEqual(values["arg_count"], 25)


class RenderArgumentsTest(unittest.TestCase):

    def test_render_uses_command_arguments(self):
        context = ActionContext(bot=_bot(), message=_message("!buy 3 hats"))
        rendered = context.render(
            "{name} ordered {args} ({arg_count} words, first={arg1})")
        self.assertEqual(rendered, "TestViewer ordered 3 hats (2 words, first=3)")

    def test_unknown_placeholders_survive(self):
        context = ActionContext(bot=_bot(), message=_message("!hi"))
        self.assertEqual(context.render("{missing} {arg1}"),
                         "{missing} {arg1}")

    def test_extra_values_still_win(self):
        context = ActionContext(bot=_bot(), message=_message("!greet ada"))
        context.extra["arg1"] = "override"
        self.assertEqual(context.render("{arg1}"), "override")


if __name__ == "__main__":
    unittest.main()
