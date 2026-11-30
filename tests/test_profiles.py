"""SQLite-backed viewer profiles."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from itc.profiles import ProfileStore


class ProfileStoreTest(unittest.TestCase):

    def setUp(self):
        self.store = ProfileStore()

    def tearDown(self):
        self.store.close()

    def test_missing_profile(self):
        self.assertIsNone(self.store.get("nobody"))
        self.assertIsNone(self.store.get(""))
        self.assertEqual(self.store.get_field("nobody", "points", 7), 7)

    def test_set_and_get(self):
        self.store.set("Ada", display_name="Ada", points=5, title="queen")
        profile = self.store.get("ada")
        self.assertIsNotNone(profile)
        self.assertEqual(profile["display_name"], "Ada")
        self.assertEqual(profile["fields"], {"points": 5, "title": "queen"})

    def test_set_merges(self):
        self.store.set("ada", points=5)
        self.store.set("ada", deaths=1)
        self.assertEqual(self.store.get("ada")["fields"],
                         {"points": 5, "deaths": 1})

    def test_add_creates_and_accumulates(self):
        self.assertEqual(self.store.add("ada", "points"), 1)
        self.assertEqual(self.store.add("ada", "points", 4), 5)
        self.assertEqual(self.store.get_field("ada", "points"), 5)

    def test_add_with_default(self):
        self.assertEqual(self.store.add("ada", "points", 2, default=10), 12)

    def test_add_keeps_fractional_values(self):
        self.assertEqual(self.store.add("ada", "ratio", 0.5), 0.5)
        self.assertEqual(self.store.add("ada", "ratio", 0.25), 0.75)

    def test_empty_login_rejected(self):
        with self.assertRaises(ValueError):
            self.store.set("", points=1)
        with self.assertRaises(ValueError):
            self.store.add("  ", "points")

    def test_count_and_top(self):
        self.store.set("ada", points=5)
        self.store.set("bob", points=12)
        self.store.set("cy", points=1)
        self.store.set("dee", title="no points")
        self.assertEqual(self.store.count(), 4)
        self.assertEqual(self.store.top("points", 2),
                         [("bob", 12.0), ("ada", 5.0)])

    def test_record_message(self):
        self.assertEqual(self.store.record_message("ada", "Ada"), 1)
        self.assertEqual(self.store.record_message("ada"), 2)
        self.assertEqual(self.store.get("ada")["messages"], 2)
        self.assertEqual(self.store.record_message(""), 0)

    def test_reset_viewer(self):
        self.store.set("ada", points=1)
        self.store.set("bob", points=2)
        self.assertEqual(self.store.reset("ada"), 1)
        self.assertIsNone(self.store.get("ada"))
        self.assertEqual(self.store.count(), 1)

    def test_reset_field(self):
        self.store.set("ada", points=1, deaths=3)
        self.assertEqual(self.store.reset("ada", "points"), 1)
        self.assertEqual(self.store.get("ada")["fields"], {"deaths": 3})

    def test_reset_field_everywhere(self):
        self.store.set("ada", points=1)
        self.store.set("bob", points=2, deaths=1)
        self.assertEqual(self.store.reset(key="points"), 2)
        self.assertEqual(self.store.get("ada")["fields"], {})
        self.assertEqual(self.store.get("bob")["fields"], {"deaths": 1})

    def test_reset_all(self):
        self.store.set("ada", points=1)
        self.store.set("bob", points=2)
        self.store.reset()
        self.assertEqual(self.store.count(), 0)

    def test_migrate_from_dicts(self):
        touched = self.store.migrate_from_dicts({
            "ada": {"points": 5},
            "@Bob": {"points": 9, "title": "b"},
            "": {"points": 1},
        })
        self.assertEqual(touched, 2)
        self.assertEqual(self.store.get_field("ada", "points"), 5)
        self.assertEqual(self.store.get_field("bob", "title"), "b")

    def test_migrate_from_dicts_merges_existing(self):
        self.store.set("ada", points=5)
        self.store.migrate_from_dicts({"ada": {"deaths": 2}})
        self.assertEqual(self.store.get("ada")["fields"],
                         {"points": 5, "deaths": 2})

    def test_migrate_from_store(self):
        store = type("D", (), {"data": {"points": {"ada": 5, "bob": 9}}})()
        touched = self.store.migrate_from_store(store, "points")
        self.assertEqual(touched, 2)
        self.assertEqual(self.store.get_field("bob", "points"), 9)

    def test_migrate_from_store_mapping_values(self):
        store = type("D", (), {
            "data": {"points": {"ada": {"points": 5, "title": "a"}}}})()
        self.store.migrate_from_store(store, "points", field="score")
        self.assertEqual(self.store.get_field("ada", "title"), "a")
        self.assertEqual(self.store.get_field("ada", "points"), 5)


class ProfileStoreFileTest(unittest.TestCase):

    def test_persists_between_instances(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nested" / "profiles.db"
            first = ProfileStore(path)
            first.add("ada", "points", 3)
            first.close()

            second = ProfileStore(path)
            try:
                self.assertEqual(second.get_field("ada", "points"), 3)
            finally:
                second.close()


if __name__ == "__main__":
    unittest.main()
