"""Tests for raffles and polls (no Twitch, OBS or aiohttp needed)."""

from __future__ import annotations

import asyncio
import unittest

from itc.events import ChatMessage, EventBus
from itc.games import Poll, Raffle


class FakeOverlay:
    def __init__(self) -> None:
        self.texts: list[str] = []
        self.alerts: list[str] = []

    async def show_text(self, text: str, **kwargs) -> None:
        self.texts.append(text)

    async def show_alert(self, text: str, **kwargs) -> None:
        self.alerts.append(text)


class FakeBot:
    def __init__(self) -> None:
        self.sent: list[str] = []
        self.overlay = FakeOverlay()
        self.events = EventBus()

    async def send(self, text: str, **kwargs) -> bool:
        self.sent.append(text)
        return True


def msg(content: str, user: str = "viewer") -> ChatMessage:
    return ChatMessage(channel="test", user_login=user, content=content,
                       display_name=user.title())


class RaffleTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.bot = FakeBot()

    async def test_entries_are_unique_and_keyword_only(self) -> None:
        raffle = Raffle(self.bot, keyword="!join", duration=0)  # type: ignore[arg-type]
        await raffle.start()
        self.assertTrue(raffle.enter(msg("!join", "alice")))
        self.assertFalse(raffle.enter(msg("!join", "alice")))
        self.assertFalse(raffle.enter(msg("hello", "bob")))
        self.assertFalse(raffle.enter(msg("!joined", "carol")))
        self.assertEqual(raffle.entry_count, 1)
        await raffle.cancel()

    async def test_timer_draws_and_announces(self) -> None:
        raffle = Raffle(self.bot, keyword="!join", duration=0.05)  # type: ignore[arg-type]
        winners = []
        raffle.on_winner.append(lambda chosen: winners.extend(chosen))
        await raffle.start()
        raffle.enter(msg("!join", "alice"))
        raffle.enter(msg("!join", "bob"))

        await asyncio.sleep(0.25)  # let the timer fire

        self.assertFalse(raffle.active)
        self.assertEqual(len(winners), 1)
        self.assertTrue(any("Raffle winner" in line for line in self.bot.sent))
        self.assertTrue(self.bot.overlay.alerts)

    async def test_no_entries_ends_cleanly(self) -> None:
        raffle = Raffle(self.bot, keyword="!join", duration=0)  # type: ignore[arg-type]
        await raffle.start()
        self.assertEqual(await raffle.draw(), [])
        self.assertFalse(raffle.active)


class PollTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.bot = FakeBot()

    async def test_vote_matching_and_changing(self) -> None:
        poll = Poll(self.bot, "Lunch?", ["Pizza", "Sushi"], duration=0)  # type: ignore[arg-type]
        await poll.start()
        self.assertEqual(poll.vote(msg("", "alice"), "pizza"), "Pizza")
        self.assertEqual(poll.vote(msg("", "bob"), "2"), "Sushi")
        # Alice changes her mind; only one vote counts.
        self.assertEqual(poll.vote(msg("", "alice"), "su"), "Sushi")
        self.assertEqual(poll.total_votes, 2)
        self.assertEqual(poll.tally()[0], ("Sushi", 2))
        await poll.finish()

    async def test_prefix_must_be_unique(self) -> None:
        poll = Poll(self.bot, "Pick", ["Cat", "Car", "Dog"], duration=0)  # type: ignore[arg-type]
        self.assertIsNone(poll.resolve_option("ca"))
        self.assertEqual(poll.resolve_option("d"), "Dog")
        self.assertIsNone(poll.resolve_option("zebra"))

    async def test_timer_finishes_and_announces(self) -> None:
        poll = Poll(self.bot, "Lunch?", ["Pizza", "Sushi"], duration=0.05)  # type: ignore[arg-type]
        await poll.start()
        poll.vote(msg("", "alice"), "Pizza")
        await asyncio.sleep(0.25)
        self.assertFalse(poll.active)
        self.assertTrue(any("Poll result" in line for line in self.bot.sent))


if __name__ == "__main__":
    unittest.main()
