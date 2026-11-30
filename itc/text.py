"""Small, dependency-free text helpers used by Studio conditions.

The helpers cover three popular stream gimmicks:

* recognising messages that have not been seen recently ("first time someone
  says this"),
* counting emoji (reaction voting), and
* a very small positive/negative word list for "does this message feel ...".

Nothing here requires a model or a network connection.
"""

from __future__ import annotations

import re
import time
import unicodedata
from collections import deque
from typing import Any

# Emoji as single "characters".  Flags, keycaps and ZWJ sequences (family,
# profession, skin tone) count once, which is what a viewer expects.
_EMOJI_RE = re.compile(
    "(?:[#*0-9]️?⃣)"                                # keycaps
    "|(?:[\U0001F1E6-\U0001F1FF]{2})"                          # flags
    "|(?:[\U0001F3F4][\U000E0061-\U000E007A]+)"               # tag flags
    "|(?:[\U0001F300-\U0001FAFF☀-⛿✀-➿"
    "⬀-⯿〰〽㊗㊙]"
    "(?:️)?[\U0001F3FB-\U0001F3FF]?"
    "(?:‍[\U0001F300-\U0001FAFF☀-➿]"
    "(?:️)?[\U0001F3FB-\U0001F3FF]?)*)"
)

_WHITESPACE_RE = re.compile(r"\s+")
_PUNCT_RE = re.compile(r"[^\w\s]+", re.UNICODE)

POSITIVE_WORDS = {
    "good", "great", "nice", "love", "loved", "awesome", "amazing", "best",
    "win", "winner", "thanks", "thank", "happy", "fun", "cool", "pog",
    "poggers", "nice", "beautiful", "perfect", "well", "yes", "yay", "wow",
    "iyi", "harika", "mükemmel", "güzel", "süper", "teşekkür", "bravo",
    "sevdim", "sevindim", "efsane", "muhteşem", "kazandım", "eğlenceli",
}
NEGATIVE_WORDS = {
    "bad", "hate", "terrible", "awful", "worst", "boring", "trash", "lag",
    "laggy", "angry", "sad", "no", "nope", "ugly", "broken", "bug", "cringe",
    "scam", "lose", "loser", "kötü", "berbat", "nefret", "saçma", "iğrenç",
    "üzücü", "kızgın", "stres", "bozuk", "yavaş", "kaybettim", "sıkıcı",
    "rezalet", "berbat",
}


def normalize_text(text: Any) -> str:
    """Case-fold, strip punctuation and collapse whitespace."""
    value = unicodedata.normalize("NFKC", str(text or ""))
    value = value.casefold().replace("’", "'")
    value = _PUNCT_RE.sub(" ", value)
    return _WHITESPACE_RE.sub(" ", value).strip()


def count_emoji(text: Any) -> int:
    """Number of emoji in ``text`` (ZWJ sequences and flags count once)."""
    return len(_EMOJI_RE.findall(str(text or "")))


def words(text: Any) -> list[str]:
    normalized = normalize_text(text)
    return [word for word in normalized.split(" ") if word]


def sentiment_score(text: Any) -> int:
    """Positive word count minus negative word count."""
    score = 0
    for word in words(text):
        if word in POSITIVE_WORDS:
            score += 1
        if word in NEGATIVE_WORDS:
            score -= 1
    return score


def sentiment(text: Any) -> str:
    """Return ``positive``, ``negative`` or ``neutral``."""
    score = sentiment_score(text)
    if score > 0:
        return "positive"
    if score < 0:
        return "negative"
    return "neutral"


class UniqueMessageTracker:
    """Remember recent messages and report whether a message is new.

    Only a bounded window is kept (``window_seconds`` and ``max_entries``), so
    memory use stays flat on a busy channel.  ``per_user`` scopes the check to
    the sender instead of the whole chat.
    """

    def __init__(self, *, window_seconds: float = 300.0,
                 max_entries: int = 2000, per_user: bool = False) -> None:
        self.window_seconds = max(1.0, float(window_seconds))
        self.max_entries = max(1, int(max_entries))
        self.per_user = per_user
        self._order: deque[tuple[float, str]] = deque()
        self._seen: set[str] = set()

    def _key(self, text: str, user: str) -> str:
        key = normalize_text(text)
        if self.per_user:
            key = f"{str(user or '').lower()}\x00{key}"
        return key

    def _evict(self, now: float) -> None:
        cutoff = now - self.window_seconds
        while self._order and (self._order[0][0] < cutoff
                               or len(self._order) >= self.max_entries):
            _, old = self._order.popleft()
            self._seen.discard(old)

    def check(self, text: Any, user: str = "") -> bool:
        """Record ``text`` and return ``True`` when it was not seen recently."""
        key = self._key(str(text or ""), user)
        if not key.strip("\x00"):
            return False
        now = time.time()
        self._evict(now)
        if key in self._seen:
            return False
        self._seen.add(key)
        self._order.append((now, key))
        return True

    def reset(self) -> None:
        self._order.clear()
        self._seen.clear()

    def __len__(self) -> int:
        return len(self._order)


__all__ = [
    "NEGATIVE_WORDS",
    "POSITIVE_WORDS",
    "UniqueMessageTracker",
    "count_emoji",
    "normalize_text",
    "sentiment",
    "sentiment_score",
    "words",
]
