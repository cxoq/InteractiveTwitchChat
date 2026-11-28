"""Rules bind a trigger to an action and are executed by the bot."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Iterable

from .actions import Action, ActionContext
from .events import ChatMessage
from .triggers import (
    EveryNthMessage,
    KeywordTrigger,
    NthMessage,
    RandomChanceTrigger,
    Trigger,
)

if TYPE_CHECKING:  # pragma: no cover
    from .bot import InteractiveBot

log = logging.getLogger(__name__)


@dataclass
class Rule:
    trigger: Trigger
    action: Action
    name: str = ""
    enabled: bool = True
    stop: bool = False
    priority: int = 0
    fires: int = 0
    last_fired: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.name:
            self.name = f"{type(self.trigger).__name__} -> {self.action.name}"

    def __repr__(self) -> str:
        return f"<Rule {self.name!r} fires={self.fires}>"


class RuleBook:
    """An ordered collection of rules with helper factories.

    >>> rules = RuleBook(bot)
    >>> rules.nth(1000, ban_author())          # ban whoever sent message 1000
    >>> rules.keyword("!dance", play_media("dance.mp4"))
    """

    def __init__(self, bot: "InteractiveBot | None" = None) -> None:
        self.bot = bot
        self.rules: list[Rule] = []

    # ------------------------------------------------------------------
    # Registration
    # ------------------------------------------------------------------
    def add(self, trigger: Trigger, action: Action, *, name: str = "",
            stop: bool = False, priority: int = 0, enabled: bool = True) -> Rule:
        rule = Rule(trigger=trigger, action=action, name=name, stop=stop,
                    priority=priority, enabled=enabled)
        self.rules.append(rule)
        log.debug("Registered rule %s", rule.name)
        if self.bot:
            self.bot.events.emit("rule_added", rule)
        return rule

    # Factory shorthands -------------------------------------------------
    def nth(self, n: int, action: Action, **kwargs: Any) -> Rule:
        """Fire once, on the Nth message."""
        return self.add(NthMessage(n), action, **kwargs)

    def every_nth(self, n: int, action: Action, **kwargs: Any) -> Rule:
        """Fire on the Nth, 2Nth, ... message."""
        return self.add(EveryNthMessage(n), action, **kwargs)

    def keyword(self, pattern: str, action: Action, *, regex: bool = False,
                ignore_case: bool = True, users: Iterable[str] | None = None,
                **kwargs: Any) -> Rule:
        return self.add(
            KeywordTrigger(pattern, regex=regex, ignore_case=ignore_case,
                           users=users),
            action, **kwargs,
        )

    def random(self, probability: float, action: Action, **kwargs: Any) -> Rule:
        return self.add(RandomChanceTrigger(probability), action, **kwargs)

    def on_message(self, action: Action, **kwargs: Any) -> Rule:
        return self.add(_AlwaysTrigger(), action, **kwargs)

    # Management ---------------------------------------------------------
    def remove(self, rule: Rule) -> None:
        if rule in self.rules:
            self.rules.remove(rule)

    def clear(self) -> None:
        self.rules.clear()

    def replace(self, rules: Iterable[Rule]) -> None:
        """Swap the whole rule set atomically (used by the visual editor)."""
        self.rules[:] = list(rules)

    def get(self, name: str) -> Rule | None:
        for rule in self.rules:
            if rule.name == name:
                return rule
        return None

    def enable(self, name: str) -> bool:
        rule = self.get(name)
        if rule:
            rule.enabled = True
        return bool(rule)

    def disable(self, name: str) -> bool:
        rule = self.get(name)
        if rule:
            rule.enabled = False
        return bool(rule)

    def describe(self) -> list[dict[str, Any]]:
        return [
            {
                "name": r.name,
                "trigger": repr(r.trigger),
                "action": r.action.name,
                "enabled": r.enabled,
                "fires": r.fires,
            }
            for r in self.rules
        ]

    # ------------------------------------------------------------------
    # Execution
    # ------------------------------------------------------------------
    async def dispatch(self, message: ChatMessage) -> list[Rule]:
        """Evaluate every rule; return the ones that fired."""
        fired: list[Rule] = []
        ordered = sorted(enumerate(self.rules),
                         key=lambda pair: (-pair[1].priority, pair[0]))
        for _, rule in ordered:
            if not rule.enabled:
                continue
            try:
                matched = await rule.trigger.check(message)
            except Exception:
                log.exception("Trigger %r raised; disabling rule %r",
                              rule.trigger, rule.name)
                rule.enabled = False
                continue
            if not matched:
                continue

            rule.fires += 1
            rule.last_fired = time.time()

            fired.append(rule)
            extra: dict[str, Any] = {}
            if self.bot is not None:
                # Visual-program variables are available as {name} placeholders.
                extra.update(getattr(self.bot, "vars", {}) or {})
            ctx = ActionContext(bot=self.bot, message=message,
                                trigger=rule.trigger, rule=rule,  # type: ignore[arg-type]
                                extra=extra)
            log.debug("Rule fired: %s", rule.name)
            if self.bot:
                self.bot.events.emit("rule_fired", (rule, message))
            try:
                await rule.action.run(ctx)
            except Exception:
                log.exception("Action for rule %r failed", rule.name)
                if self.bot:
                    self.bot.events.emit("rule_error", rule)
            if rule.stop:
                break
        return fired


class _AlwaysTrigger(Trigger):
    name = "AlwaysTrigger"

    async def check(self, message: ChatMessage) -> bool:
        return True
