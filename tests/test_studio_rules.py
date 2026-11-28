"""Rule identity and dictionary limits used by the Studio dashboard."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from itc.dicts import MAX_ENTRIES, DictStore
from itc.rules import Rule
from itc.studio.config_store import load_ui, save_ui
from itc.studio.runtime import _rule_keys


def rule(name: str, **metadata: object) -> Rule:
    return Rule(trigger="t", action="a", name=name, metadata=dict(metadata))


class RuleKeyTests(unittest.TestCase):
    def test_same_name_rules_get_distinct_keys(self) -> None:
        keys = _rule_keys([rule("ping"), rule("ping")])
        self.assertEqual(keys, ["code:ping#0", "code:ping#1"])

    def test_block_ids_are_stable_and_preferred(self) -> None:
        keys = _rule_keys([
            rule("ping", block_id="abc"),
            rule("ping", block_id="def"),
            rule("ping"),
        ])
        self.assertEqual(keys, ["block:abc", "block:def", "code:ping#0"])

    def test_empty_block_id_falls_back_to_name(self) -> None:
        self.assertEqual(_rule_keys([rule("x", block_id="")]), ["code:x#0"])


class UiPersistenceTests(unittest.TestCase):
    def test_rule_fires_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            save_ui(Path(tmp), {"ruleFires": {"code:x#0": 3}})
            self.assertEqual(load_ui(Path(tmp))["ruleFires"], {"code:x#0": 3})


class DictCapTests(unittest.TestCase):
    def test_oldest_entries_are_dropped_past_the_cap(self) -> None:
        store = DictStore(path=None, autosave=False)
        for index in range(MAX_ENTRIES + 7):
            store.set("points", f"viewer{index}", index)
        self.assertEqual(store.count("points"), MAX_ENTRIES)
        self.assertFalse(store.has("points", "viewer0"))
        self.assertTrue(store.has("points", f"viewer{MAX_ENTRIES + 6}"))

    def test_increment_respects_the_cap(self) -> None:
        store = DictStore(path=None, autosave=False)
        store.data["points"] = {f"k{i}": 1 for i in range(MAX_ENTRIES)}
        store.increment("points", "newcomer", 1)
        self.assertEqual(store.count("points"), MAX_ENTRIES)
        self.assertTrue(store.has("points", "newcomer"))


if __name__ == "__main__":
    unittest.main()
