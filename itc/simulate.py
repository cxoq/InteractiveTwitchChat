"""A fake chat simulator so you can test rules without going live.

``python run.py --simulate 1000 --speed 0`` pushes 1000 synthetic messages
through the exact same pipeline as real chat, which makes it easy to check
"ban the author of message 1000" before streaming.
"""

from __future__ import annotations

import asyncio
import logging
import random
from datetime import datetime
from typing import TYPE_CHECKING

from .events import ChatMessage

if TYPE_CHECKING:  # pragma: no cover
    from .bot import InteractiveBot

log = logging.getLogger(__name__)

USERS = [
    "pixelpete", "lurkerlarry", "chatgremlin", "moddy", "sleepydan",
    "clipfiend", "nyx", "beanboi", "turbotina", "gamer_dad",
    "stinkyfingers", "waffle", "zephyr", "moonmoonfan", "glitchy",
    "sadcat", "hypebeast", "toaster", "kebab", "wizardliz",
    "rocket", "tinyhat", "oops", "bingus", "chadly",
    "snacc", "lorekeeper", "emoji_andy", "quietkid", "dogwater",
]

CHATTER = [
    "LETS GOOO", "that was insane", "W", "L", "chat is this real",
    "no way", "clip it", "OMEGALUL", "KEKW", "hi chat",
    "first time here, love the stream", "PogChamp", "what is happening",
    "the editing is crazy", "give me the clip", "this is peak content",
    "chat behave", "I can't believe that worked", "again again again",
    "monkaS", "he's cooking", "actual cinema", "gg", "ratio",
    "im crying", "poggies", "do it again", "that's so scuffed",
    "imagine", "5Head",
]

KEYWORDS = ["!dance", "hype", "!dance", "wow"]


class ChatSimulator:
    """Feed scripted messages into the bot at a configurable speed."""

    def __init__(
        self,
        bot: "InteractiveBot",
        *,
        count: int = 1000,
        delay: float = 0.02,
        seed: int | None = None,
        keep_alive: bool = False,
    ) -> None:
        self.bot = bot
        self.count = max(1, count)
        self.delay = max(0.0, delay)
        self.random = random.Random(seed)
        self.keep_alive = keep_alive
        self._stopping = False

    # ------------------------------------------------------------------
    def make_message(self, index: int) -> ChatMessage:
        is_streamer = index % 250 == 0
        if is_streamer:
            login = "streamer"
        else:
            login = self.random.choice(USERS)

        if self.bot.active_poll and self.bot.active_poll.active and \
                self.random.random() < 0.35:
            option = self.random.choice(self.bot.active_poll.options)
            content = f"!vote {option}"
        elif self.bot.active_raffle and self.bot.active_raffle.active and \
                self.random.random() < 0.45:
            content = self.bot.active_raffle.keyword
        elif self.random.random() < 0.08:
            content = self.random.choice(KEYWORDS)
        else:
            content = self.random.choice(CHATTER)

        return ChatMessage(
            channel=self.bot.channel,
            user_login=login,
            content=content,
            display_name="Streamer" if is_streamer else login,
            user_id=f"sim-{abs(hash(login)) % 100000}",
            message_id=f"sim-msg-{index}",
            is_broadcaster=is_streamer,
            is_mod=login == "moddy",
            is_subscriber=self.random.random() < 0.3,
            timestamp=datetime.now(),
            tags={"simulated": "1"},
        )

    # ------------------------------------------------------------------
    async def run(self) -> None:
        log.info("Simulating %d chat messages (delay=%.3fs)...", self.count, self.delay)
        for index in range(1, self.count + 1):
            if self._stopping:
                break
            await self.bot.handle_message(self.make_message(index))
            if index % 100 == 0:
                log.info("Simulated %d/%d messages", index, self.count)
            if self.delay:
                await asyncio.sleep(self.delay)

        if self._stopping:
            return

        if self.bot.active_raffle and self.bot.active_raffle.active:
            await self.bot.active_raffle.draw()
        if self.bot.active_poll and self.bot.active_poll.active:
            await self.bot.active_poll.finish()

        log.info("Simulation finished. %d messages processed, %d rule(s) fired.",
                 self.bot.message_count,
                 sum(1 for rule in self.bot.rules.rules if rule.fires))

        if self.keep_alive:
            log.info("Simulation done; bot stays alive. Press Ctrl+C to exit.")
            return
        await self.bot.stop()

    async def stop(self) -> None:
        self._stopping = True
