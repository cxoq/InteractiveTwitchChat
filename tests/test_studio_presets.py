"""Presets must stay valid in both editors.

Every preset ships a simple-language source and a visual workspace.  If the
catalogue, the DSL grammar or the block compiler drift apart, these tests fail
before a streamer ever sees a broken template.
"""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from itc.studio.compiler import ProgramCompiler
from itc.studio.dsl import EXAMPLES, compile_dsl
from itc.studio.presets import PRESETS, PRESETS_BY_ID, presets_payload


class _StubBot:
    def __init__(self) -> None:
        self.config = SimpleNamespace(commands=SimpleNamespace(
            prefix="!", admin_users=[], allow_mods=True))


def _dsl(source):
    return compile_dsl(_StubBot(), source)


def _workspace(workspace):
    return ProgramCompiler(_StubBot()).compile(workspace)


class PresetCatalogueTest(unittest.TestCase):

    def test_catalogue_is_not_empty_and_ids_are_unique(self):
        self.assertGreaterEqual(len(PRESETS), 5)
        ids = [preset["id"] for preset in PRESETS]
        self.assertEqual(len(ids), len(set(ids)))

    def test_word_budget_is_available(self):
        preset = PRESETS_BY_ID["word_budget"]
        self.assertIn("dict", preset["source"])
        self.assertIn("budget", preset["source"])

    def test_every_preset_has_both_forms_and_both_languages(self):
        for preset in PRESETS:
            with self.subTest(preset=preset["id"]):
                self.assertTrue(preset["source"].strip())
                self.assertIn("blocks", preset["workspace"])
                for language in ("en", "tr"):
                    self.assertTrue(preset["name"].get(language))
                    self.assertTrue(preset["description"].get(language))

    def test_examples_dropdown_exposes_presets(self):
        for preset in PRESETS:
            with self.subTest(preset=preset["id"]):
                self.assertIn(preset["id"], EXAMPLES)
                self.assertEqual(EXAMPLES[preset["id"]], preset["source"])


class PresetCompilationTest(unittest.TestCase):

    def test_preset_sources_compile(self):
        for preset in PRESETS:
            with self.subTest(preset=preset["id"]):
                program = _dsl(preset["source"])
                self.assertFalse(
                    program.has_errors,
                    [issue.message for issue in program.errors],
                )
                self.assertGreaterEqual(len(program.rules), 1)

    def test_preset_workspaces_compile(self):
        for preset in PRESETS:
            with self.subTest(preset=preset["id"]):
                program = _workspace(preset["workspace"])
                self.assertFalse(
                    program.has_errors,
                    [issue.message for issue in program.errors],
                )
                self.assertGreaterEqual(len(program.rules), 1)

    def test_both_forms_produce_the_same_number_of_rules(self):
        for preset in PRESETS:
            with self.subTest(preset=preset["id"]):
                source_rules = len(_dsl(preset["source"]).rules)
                visual_rules = len(_workspace(preset["workspace"]).rules)
                self.assertEqual(source_rules, visual_rules)

    def test_workspace_ids_are_unique_inside_each_preset(self):
        for preset in PRESETS:
            ids = []

            def walk(block):
                if not isinstance(block, dict):
                    return
                if block.get("id"):
                    ids.append(block["id"])
                for value in (block.get("inputs") or {}).values():
                    if isinstance(value, dict):
                        walk(value.get("block"))
                if isinstance(block.get("next"), dict):
                    walk(block["next"].get("block"))

            for top in preset["workspace"]["blocks"]["blocks"]:
                walk(top)
            with self.subTest(preset=preset["id"]):
                self.assertEqual(len(ids), len(set(ids)))


class PresetPayloadTest(unittest.TestCase):

    def test_payload_is_json_friendly_and_defensive(self):
        payload = presets_payload()
        self.assertEqual(len(payload), len(PRESETS))
        first = payload[0]
        self.assertIn("source", first)
        self.assertIn("workspace", first)
        first["name"]["en"] = "mutated"
        self.assertNotEqual(
            PRESETS[0]["name"]["en"], "mutated",
            "presets_payload must not expose the live catalogue",
        )


if __name__ == "__main__":
    unittest.main()
