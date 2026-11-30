"""Chat games: raffles and polls.  Both are driven by normal chat messages."""

from __future__ import annotations

import asyncio
import logging
import random
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Awaitable, Callable

from .events import ChatMessage
from .utils import human_duration

if TYPE_CHECKING:  # pragma: no cover
    from .bot import InteractiveBot

log = logging.getLogger(__name__)

WinnerCallback = Callable[[list[ChatMessage]], Awaitable[None] | None]


@dataclass
class Raffle:
    """Keyword-entry raffle with an optional timer.

    >>> raffle = await bot.start_raffle(duration=120, keyword="join")
    >>> # chat types join ... after 2 minutes the winner is announced
    """

    bot: "InteractiveBot"
    keyword: str = "join"
    duration: float = 120.0
    winners: int = 1
    announce: bool = True
    active: bool = False
    entries: dict[str, ChatMessage] = field(default_factory=dict)
    on_winner: list[WinnerCallback] = field(default_factory=list)
    _timer: asyncio.Task[None] | None = field(default=None, repr=False)

    # ------------------------------------------------------------------
    def matches(self, message: ChatMessage) -> bool:
        if not self.active:
            return False
        text = message.content.strip().lower()
        key = self.keyword.strip().lower().lstrip("!")
        if not key:
            return False
        commands = getattr(getattr(self.bot, "config", None), "commands", None)
        prefix = str(getattr(commands, "prefix", "!") or "!")
        keys = {key}
        if prefix:
            keys.add((prefix + key).lower())
        return any(text == candidate or text.startswith(candidate + " ")
                   for candidate in keys)

    def enter(self, message: ChatMessage) -> bool:
        """Add one entry; returns False unless the message matches the keyword."""
        if not self.matches(message):
            return False
        if message.user_login in self.entries:
            return False
        self.entries[message.user_login] = message
        self.bot.events.emit("raffle_entry", (self, message))
        return True

    @property
    def entry_count(self) -> int:
        return len(self.entries)

    # ------------------------------------------------------------------
    async def start(self) -> "Raffle":
        self.active = True
        self.entries.clear()
        log.info("Raffle started (keyword=%s, %.0fs)", self.keyword, self.duration)
        if self.announce:
            await self.bot.send(
                f"Raffle started! Type {self.keyword} to enter — drawing in "
                f"{human_duration(self.duration)}."
            )
        await self.bot.overlay.show_text(
            f"RAFFLE! Type {self.keyword} to enter", duration=8, position="top",
        )
        self.bot.events.emit("raffle_started", self)
        if self.duration > 0:
            self._timer = asyncio.create_task(self._countdown(), name="raffle-timer")
        return self

    async def _countdown(self) -> None:
        try:
            await asyncio.sleep(self.duration)
            await self.draw()
        except asyncio.CancelledError:
            return

    async def stop_timer(self) -> None:
        timer, self._timer = self._timer, None
        # When the timer itself is drawing/finishing, it is the current task:
        # cancelling it would abort the announcement halfway through.
        if timer and not timer.done() and timer is not asyncio.current_task():
            timer.cancel()
            await asyncio.gather(timer, return_exceptions=True)

    async def draw(self, *, announce: bool = True) -> list[ChatMessage]:
        """Pick winner(s), announce them and close the raffle."""
        if not self.active:
            return []
        self.active = False
        await self.stop_timer()

        pool = list(self.entries.values())
        if not pool:
            if announce:
                await self.bot.send("Raffle ended with no entries. Sadge")
            await self.bot.overlay.show_text("Raffle: no entries", duration=5)
            self.bot.events.emit("raffle_ended", self)
            return []

        count = min(self.winners, len(pool))
        chosen = random.sample(pool, count)
        names = ", ".join(m.display_name for m in chosen)
        log.info("Raffle winners: %s", names)

        if announce:
            await self.bot.send(f"Raffle winner{'s' if count > 1 else ''}: {names}")
            await self.bot.overlay.show_alert(
                names, duration=8, title="RAFFLE WINNER!"
            )
        for callback in self.on_winner:
            try:
                result = callback(chosen)
                if result is not None and hasattr(result, "__await__"):
                    await result
            except Exception:
                log.exception("Raffle winner callback failed")

        self.bot.events.emit("raffle_ended", self)
        return chosen

    async def cancel(self) -> None:
        self.active = False
        await self.stop_timer()
        if self.announce:
            await self.bot.send("Raffle cancelled.")
        self.bot.events.emit("raffle_ended", self)


@dataclass
class Poll:
    """Simple chat vote: ``!vote <option>``.  One vote per user, changeable."""

    bot: "InteractiveBot"
    question: str
    options: list[str]
    duration: float = 120.0
    active: bool = False
    votes: dict[str, dict[str, str]] = field(default_factory=dict)
    on_finish: list[Callable[[list[tuple[str, int]]], Awaitable[None] | None]] = \
        field(default_factory=list)
    _timer: asyncio.Task[None] | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        self.votes = {option: {} for option in self.options}

    # ------------------------------------------------------------------
    def resolve_option(self, raw: str) -> str | None:
        choice = raw.strip()
        if not choice:
            return None
        lowered = choice.lower()
        for index, option in enumerate(self.options, start=1):
            if lowered == option.lower() or choice == str(index):
                return option
        # Allow a unique prefix, e.g. "!vote pi" -> "Pizza".
        matches = [o for o in self.options if o.lower().startswith(lowered)]
        return matches[0] if len(matches) == 1 else None

    def vote(self, message: ChatMessage, raw: str) -> str | None:
        if not self.active:
            return None
        option = self.resolve_option(raw)
        if option is None:
            return None
        for voters in self.votes.values():
            voters.pop(message.user_login, None)
        self.votes[option][message.user_login] = message.display_name
        self.bot.events.emit("poll_vote", (self, message, option))
        return option

    def tally(self) -> list[tuple[str, int]]:
        return sorted(
            ((option, len(voters)) for option, voters in self.votes.items()),
            key=lambda item: item[1], reverse=True,
        )

    @property
    def total_votes(self) -> int:
        return sum(len(voters) for voters in self.votes.values())

    # ------------------------------------------------------------------
    async def start(self) -> "Poll":
        self.active = True
        options = "  ".join(
            f"{index}) {option}" for index, option in enumerate(self.options, 1)
        )
        log.info("Poll started: %s", self.question)
        await self.bot.send(
            f"{self.question} — vote with !vote <option>: {options} "
            f"({human_duration(self.duration)})"
        )
        await self.bot.overlay.show_text(
            f"POLL: {self.question} — !vote", duration=10, position="top",
        )
        self.bot.events.emit("poll_started", self)
        if self.duration > 0:
            self._timer = asyncio.create_task(self._countdown(), name="poll-timer")
        return self

    async def _countdown(self) -> None:
        try:
            await asyncio.sleep(self.duration)
            await self.finish()
        except asyncio.CancelledError:
            return

    async def stop_timer(self) -> None:
        timer, self._timer = self._timer, None
        # When the timer itself is drawing/finishing, it is the current task:
        # cancelling it would abort the announcement halfway through.
        if timer and not timer.done() and timer is not asyncio.current_task():
            timer.cancel()
            await asyncio.gather(timer, return_exceptions=True)

    async def finish(self, *, announce: bool = True) -> list[tuple[str, int]]:
        if not self.active:
            return self.tally()
        self.active = False
        await self.stop_timer()
        results = self.tally()

        if announce:
            if self.total_votes == 0:
                await self.bot.send("Poll ended with no votes.")
            else:
                summary = " | ".join(f"{option}: {count}" for option, count in results)
                winner = results[0][0]
                await self.bot.send(f"Poll result — {summary}. Winner: {winner}!")
                await self.bot.overlay.show_alert(
                    f"{winner} ({results[0][1]} votes)", duration=8,
                    title=self.question,
                )
        for callback in self.on_finish:
            try:
                result = callback(results)
                if result is not None and hasattr(result, "__await__"):
                    await result
            except Exception:
                log.exception("Poll finish callback failed")
        self.bot.events.emit("poll_ended", self)
        return results
