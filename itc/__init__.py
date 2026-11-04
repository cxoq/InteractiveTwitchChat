"""InteractiveTwitchChat — make Twitch chat drive your stream.

The public API is lazy-loaded so importing a single submodule (for example
``itc.triggers`` in a unit test) does not require every dependency.
"""

from __future__ import annotations

import importlib
from typing import Any

__version__ = "1.0.0"

_LAZY: dict[str, str] = {
    "Config": ".config",
    "ConfigError": ".config",
    "ChatMessage": ".events",
    "EventBus": ".events",
    "InteractiveBot": ".bot",
    "MediaItem": ".media",
    "MediaQueue": ".media",
    "Rule": ".rules",
    "RuleBook": ".rules",
    "Raffle": ".games",
    "Poll": ".games",
    "Trigger": ".triggers",
    "KeywordTrigger": ".triggers",
    "EveryNthMessage": ".triggers",
    "NthMessage": ".triggers",
    "RandomChanceTrigger": ".triggers",
    "CooldownTrigger": ".triggers",
    "BurstTrigger": ".triggers",
    "AnyTrigger": ".triggers",
    "AllTrigger": ".triggers",
    "Action": ".actions",
    "ActionContext": ".actions",
    "Speaker": ".tts",
    "ChatSimulator": ".simulate",
}

__all__ = list(_LAZY)


def __getattr__(name: str) -> Any:
    target = _LAZY.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module = importlib.import_module(target, __name__)
    value = getattr(module, name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(list(globals()) + __all__)
