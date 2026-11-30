"""Composable triggers: the "when" half of a chat rule.

Every trigger implements ``async def check(message) -> bool``.  Triggers are
stateful objects, so create one instance per rule and keep a reference to it
(``RuleBook`` does this for you).
"""

from __future__ import annotations

import re
import time
from collections import deque
from collections.abc import Iterable
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from .events import ChatMessage


class Trigger:
    """Base class for all triggers."""

    name = "Trigger"

    async def check(self, message: "ChatMessage") -> bool:
        raise NotImplementedError

    def reset(self) -> None:
        """Clear any state (queues, counters, cooldowns)."""

    def __repr__(self) -> str:
        return f"<{self.name}>"

    async def __call__(self, message: "ChatMessage") -> bool:
        return await self.check(message)


class KeywordTrigger(Trigger):
    """Fires when a message contains a keyword or matches a regex.

    >>> t = KeywordTrigger("!dance")
    >>> await t.check(msg("hey !DANCE now"))   # True (case-insensitive)
    """

    name = "KeywordTrigger"

    def __init__(
        self,
        pattern: str,
        *,
        regex: bool = False,
        ignore_case: bool = True,
        users: Iterable[str] | None = None,
        whole_word: bool = False,
    ) -> None:
        self.pattern = pattern
        self.regex = regex
        self.ignore_case = ignore_case
        self.whole_word = whole_word
        self.users = {u.lower().lstrip("@") for u in users} if users else None
        flags = re.IGNORECASE if ignore_case else 0
        if regex:
            self._compiled = re.compile(pattern, flags)
        elif whole_word:
            self._compiled = re.compile(rf"(?<!\w){re.escape(pattern)}(?!\w)", flags)
        else:
            self._compiled = re.compile(re.escape(pattern), flags)

    @property
    def expression(self) -> re.Pattern[str]:
        return self._compiled

    async def check(self, message: "ChatMessage") -> bool:
        if self.users is not None and message.user_login not in self.users:
            return False
        return self._compiled.search(message.content) is not None

    def __repr__(self) -> str:
        return f"<KeywordTrigger {self.pattern!r}>"


class UserTrigger(Trigger):
    """Fires only for specific users (mods/broadcaster optionally included)."""

    name = "UserTrigger"

    def __init__(self, users: Iterable[str], *, include_mods: bool = False) -> None:
        self.users = {u.lower().lstrip("@") for u in users}
        self.include_mods = include_mods

    async def check(self, message: "ChatMessage") -> bool:
        if self.include_mods and (message.is_mod or message.is_broadcaster):
            return True
        return message.user_login in self.users


class EveryNthMessage(Trigger):
    """Fires on the Nth, 2Nth, 3Nth... message.

    This is the trigger behind classics like "ban the author of the 1000th
    message".  Use ``.count`` to read the running total.
    """

    name = "EveryNthMessage"

    def __init__(self, n: int, *, start_at: int = 0) -> None:
        if n < 1:
            raise ValueError("n must be >= 1")
        self.n = n
        self.start_at = start_at
        self.count = 0

    def reset(self) -> None:
        self.count = 0

    async def check(self, message: "ChatMessage") -> bool:
        self.count += 1
        return self.count >= self.start_at and self.count % self.n == 0

    def __repr__(self) -> str:
        return f"<EveryNthMessage n={self.n} count={self.count}>"


class NthMessage(Trigger):
    """Fires exactly once, on the Nth message, then goes dormant."""

    name = "NthMessage"

    def __init__(self, n: int) -> None:
        if n < 1:
            raise ValueError("n must be >= 1")
        self.n = n
        self.count = 0
        self.fired = False

    def reset(self) -> None:
        self.count = 0
        self.fired = False

    async def check(self, message: "ChatMessage") -> bool:
        if self.fired:
            return False
        self.count += 1
        if self.count >= self.n:
            self.fired = True
            return True
        return False

    def __repr__(self) -> str:
        return f"<NthMessage n={self.n} count={self.count}>"


class RandomChanceTrigger(Trigger):
    """Fires with probability ``p`` for every message (``p`` in 0..1)."""

    name = "RandomChanceTrigger"

    def __init__(self, p: float, *, seed: int | None = None) -> None:
        if not 0.0 <= p <= 1.0:
            raise ValueError("p must be between 0 and 1")
        import random

        self.p = p
        self._random = random.Random(seed)

    async def check(self, message: "ChatMessage") -> bool:
        return self._random.random() < self.p


class CooldownTrigger(Trigger):
    """Wraps a trigger and limits it to once per ``seconds``."""

    name = "CooldownTrigger"

    def __init__(self, trigger: Trigger, seconds: float,
                 *, global_cooldown: bool = True) -> None:
        self.trigger = trigger
        self.seconds = seconds
        self.global_cooldown = global_cooldown
        self._last: dict[str, float] = {}

    def reset(self) -> None:
        self.trigger.reset()
        self._last.clear()

    async def check(self, message: "ChatMessage") -> bool:
        if not await self.trigger.check(message):
            return False
        key = "*" if self.global_cooldown else message.user_login
        now = time.monotonic()
        # A missing key must count as "never fired", not as time 0.  On Windows
        # time.monotonic() counts seconds since boot, so 0.0 would block the
        # first message of any rule with a cooldown longer than the uptime.
        last = self._last.get(key, float("-inf"))
        if now - last < self.seconds:
            return False
        self._last[key] = now
        return True

    def __repr__(self) -> str:
        return f"<CooldownTrigger {self.seconds}s around {self.trigger!r}>"


class OnceTrigger(Trigger):
    """Fires only the first time the wrapped trigger matches."""

    name = "OnceTrigger"

    def __init__(self, trigger: Trigger) -> None:
        self.trigger = trigger
        self.fired = False

    def reset(self) -> None:
        self.trigger.reset()
        self.fired = False

    async def check(self, message: "ChatMessage") -> bool:
        if self.fired:
            return False
        if await self.trigger.check(message):
            self.fired = True
            return True
        return False


class BurstTrigger(Trigger):
    """Fires when ``count`` messages arrive within ``seconds``, then resets.

    Useful for "chat spams X → do something" moments.
    """

    name = "BurstTrigger"

    def __init__(self, count: int, seconds: float) -> None:
        if count < 1:
            raise ValueError("count must be >= 1")
        self.count = count
        self.seconds = seconds
        self._timestamps: deque[float] = deque()

    def reset(self) -> None:
        self._timestamps.clear()

    async def check(self, message: "ChatMessage") -> bool:
        now = time.monotonic()
        self._timestamps.append(now)
        while self._timestamps and now - self._timestamps[0] > self.seconds:
            self._timestamps.popleft()
        if len(self._timestamps) >= self.count:
            self._timestamps.clear()
            return True
        return False


class IntervalTrigger(Trigger):
    """Fires at most once every ``seconds`` wall-clock seconds.

    Unlike :class:`CooldownTrigger` this does not need an inner match; pair it
    with a keyword trigger via :class:`AllTrigger` for "keyword, but at most
    once a minute".
    """

    name = "IntervalTrigger"

    def __init__(self, seconds: float) -> None:
        self.seconds = seconds
        self._last = float("-inf")

    def reset(self) -> None:
        self._last = float("-inf")

    async def check(self, message: "ChatMessage") -> bool:
        now = time.monotonic()
        if now - self._last >= self.seconds:
            self._last = now
            return True
        return False


class AnyTrigger(Trigger):
    """Fires when any child trigger fires (children are still evaluated)."""

    name = "AnyTrigger"

    def __init__(self, *triggers: Trigger) -> None:
        if not triggers:
            raise ValueError("AnyTrigger needs at least one trigger")
        self.triggers = triggers

    def reset(self) -> None:
        for trigger in self.triggers:
            trigger.reset()

    async def check(self, message: "ChatMessage") -> bool:
        result = False
        for trigger in self.triggers:
            if await trigger.check(message):
                result = True
        return result


class AllTrigger(Trigger):
    """Fires when every child trigger fires for the same message.

    Stateless children (keywords, user checks) are the sensible choice here.
    """

    name = "AllTrigger"

    def __init__(self, *triggers: Trigger) -> None:
        if not triggers:
            raise ValueError("AllTrigger needs at least one trigger")
        self.triggers = triggers

    def reset(self) -> None:
        for trigger in self.triggers:
            trigger.reset()

    async def check(self, message: "ChatMessage") -> bool:
        results = [await trigger.check(message) for trigger in self.triggers]
        return all(results)


class NotTrigger(Trigger):
    """Inverts a trigger."""

    name = "NotTrigger"

    def __init__(self, trigger: Trigger) -> None:
        self.trigger = trigger

    def reset(self) -> None:
        self.trigger.reset()

    async def check(self, message: "ChatMessage") -> bool:
        return not await self.trigger.check(message)


# Handy aliases used in the docs.
every_nth = EveryNthMessage
keyword = KeywordTrigger
