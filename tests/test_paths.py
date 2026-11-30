"""Data-folder preparation and the read-only fallback."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from itc.studio.paths import prepare_data_dir


class PrepareDataDirTest(unittest.TestCase):

    def test_creates_media_and_logs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data"
            result = prepare_data_dir(root)
            self.assertEqual(result, root.resolve())
            self.assertTrue((root / "media").is_dir())
            self.assertTrue((root / "logs").is_dir())

    def test_read_only_folder_falls_back_to_user_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            blocker = Path(tmp) / "blocked"
            blocker.write_text("not a folder", encoding="utf-8")
            home = Path(tmp) / "home"
            with mock.patch(
                    "itc.studio.paths.default_data_dir", return_value=home):
                result = prepare_data_dir(blocker / "data")
            self.assertEqual(result, home.resolve())
            self.assertTrue((home / "media").is_dir())
            self.assertTrue((home / "logs").is_dir())

    def test_fallback_path_itself_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            blocker = Path(tmp) / "blocked"
            blocker.write_text("not a folder", encoding="utf-8")
            target = blocker / "data"
            with mock.patch(
                    "itc.studio.paths._fallback_candidates",
                    return_value=[target]):
                with self.assertRaises(OSError):
                    prepare_data_dir(target)


if __name__ == "__main__":
    unittest.main()
