"""Text helpers, their Studio triggers and the matching DSL keywords."""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest import mock

from itc.events import ChatMessage
from itc.studio.dsl import compile_dsl
from itc.studio.extras import (
    EmojiCountTrigger,
    SentimentTrigger,
    UniqueMessageTrigger,
)
from itc.text import (
    UniqueMessageTracker,
    count_emoji,
    normalize_text,
    sentiment,
    sentiment_score,
    words,
)


def _message(text: str, user: str = "ada") -> ChatMessage:
    return ChatMessage(channel="test", user_login=user, content=text)


class NormalizeTest(unittest.TestCase):

    def test_case_and_whitespace(self):
        self.assertEqual(normalize_text("  Héllo,   WORLD!! "), "héllo world")

    def test_punctuation_becomes_space(self):
        self.assertEqual(normalize_text("nice!!!shot"), "nice shot")

    def test_empty(self):
        self.assertEqual(normalize_text(None), "")
        self.assertEqual(words(None), [])

    def test_words(self):
        self.assertEqual(words("First   WIN, gg"), ["first", "win", "gg"])


class EmojiCountTest(unittest.TestCase):

    def test_single(self):
        self.assertEqual(count_emoji("nice 😀"), 1)

    def test_multiple(self):
        self.assertEqual(count_emoji("😀😀"), 2)

    def test_flag_counts_once(self):
        self.assertEqual(count_emoji("🇹🇷"), 1)

    def test_family_counts_once(self):
        self.assertEqual(count_emoji("👨‍👩‍👧‍👦"), 1)

    def test_skin_tone_counts_once(self):
        self.assertEqual(count_emoji("👍🏽"), 1)
        self.assertEqual(count_emoji("👋🏿"), 1)

    def test_keycap_counts_once(self):
        self.assertEqual(count_emoji("1️⃣"), 1)

    def test_mixed(self):
        self.assertEqual(
            count_emoji("nice 😀😀 👍🏽 👨‍👩‍👧‍👦 🇹🇷 1️⃣"), 6)

    def test_plain_text(self):
        self.assertEqual(count_emoji("hello world"), 0)
        self.assertEqual(count_emoji(""), 0)


class SentimentTest(unittest.TestCase):

    def test_positive(self):
        self.assertEqual(sentiment("good stream, loved it"), "positive")
        self.assertEqual(sentiment("harika yayın"), "positive")

    def test_negative(self):
        self.assertEqual(sentiment("this is terrible and broken"),
                         "negative")
        self.assertEqual(sentiment("kötü ve berbat"), "negative")

    def test_neutral(self):
        self.assertEqual(sentiment("hello chat"), "neutral")
        self.assertEqual(sentiment(""), "neutral")

    def test_score_cancels_out(self):
        self.assertEqual(sentiment_score("good but bad"), 0)
        self.assertEqual(sentiment("good but bad"), "neutral")


class UniqueMessageTrackerTest(unittest.TestCase):

    def test_first_message_is_unique_and_repeat_is_not(self):
        tracker = UniqueMessageTracker()
        self.assertTrue(tracker.check("hello chat", "ada"))
        self.assertFalse(tracker.check("hello chat", "bob"))

    def test_normalisation_ignores_case_and_punctuation(self):
        tracker = UniqueMessageTracker()
        self.assertTrue(tracker.check("Hello, chat!", "ada"))
        self.assertFalse(tracker.check("hello chat", "bob"))

    def test_empty_is_never_unique(self):
        tracker = UniqueMessageTracker()
        self.assertFalse(tracker.check("", "ada"))
        self.assertFalse(tracker.check("   ", "ada"))
        self.assertEqual(len(tracker), 0)

    def test_per_user_scope(self):
        tracker = UniqueMessageTracker(per_user=True)
        self.assertTrue(tracker.check("hi", "ada"))
        self.assertTrue(tracker.check("hi", "bob"))
        self.assertFalse(tracker.check("hi", "ada"))

    def test_window_expiry(self):
        tracker = UniqueMessageTracker(window_seconds=10)
        with mock.patch("itc.text.time.time", return_value=100.0):
            self.assertTrue(tracker.check("hi", "ada"))
            self.assertFalse(tracker.check("hi", "ada"))
        with mock.patch("itc.text.time.time", return_value=120.0):
            self.assertTrue(tracker.check("hi", "ada"))

    def test_reset(self):
        tracker = UniqueMessageTracker()
        tracker.check("hi", "ada")
        tracker.reset()
        self.assertEqual(len(tracker), 0)
        self.assertTrue(tracker.check("hi", "ada"))


class TextTriggerTest(unittest.IsolatedAsyncioTestCase):

    async def test_unique_trigger(self):
        bot = SimpleNamespace()
        trigger = UniqueMessageTrigger(bot)
        self.assertTrue(await trigger.check(_message("first!")))
        self.assertFalse(await trigger.check(_message("first!")))
        self.assertFalse(await trigger.check(_message("first!", user="bob")))
        self.assertTrue(await trigger.check(_message("second!")))

    async def test_unique_trigger_ignores_empty(self):
        trigger = UniqueMessageTrigger(SimpleNamespace())
        self.assertFalse(await trigger.check(_message("   ")))

    async def test_emoji_trigger_operators(self):
        trigger = EmojiCountTrigger(">=", 2)
        self.assertTrue(await trigger.check(_message("😀😀")))
        self.assertFalse(await trigger.check(_message("😀")))

        exact = EmojiCountTrigger("=", 1)
        self.assertTrue(await exact.check(_message("hi 🇹🇷")))

    async def test_sentiment_trigger(self):
        negative = SentimentTrigger("negative")
        self.assertTrue(await negative.check(_message("this is awful")))
        self.assertFalse(await negative.check(_message("this is great")))
        self.assertFalse(await negative.check(_message("  ")))


class TextDslTest(unittest.TestCase):

    def _bot(self):
        return SimpleNamespace(config=SimpleNamespace(commands=SimpleNamespace(
            prefix="!", admin_users=[], allow_mods=True)))

    def _compile(self, condition: str):
        source = f'when {condition}\n    say "ok"\n'
        program = compile_dsl(self._bot(), source)
        self.assertFalse(program.has_errors,
                         [i.message for i in program.errors])
        return program.rules[0].trigger

    def test_unique_message(self):
        trigger = self._compile("message is unique")
        self.assertIsInstance(trigger, UniqueMessageTrigger)

    def test_emoji_count(self):
        trigger = self._compile("emoji count at least 3")
        self.assertIsInstance(trigger, EmojiCountTrigger)
        self.assertEqual((trigger.operator, trigger.count), (">=", 3))

    def test_emoji_count_with_is(self):
        trigger = self._compile("the emoji count is exactly 2")
        self.assertEqual((trigger.operator, trigger.count), ("=", 2))

    def test_message_feels(self):
        trigger = self._compile('message feels "negative"')
        self.assertIsInstance(trigger, SentimentTrigger)
        self.assertEqual(trigger.label, "negative")

    def test_message_feels_without_quotes(self):
        trigger = self._compile("message feels positive")
        self.assertEqual(trigger.label, "positive")


if __name__ == "__main__":
    unittest.main()
