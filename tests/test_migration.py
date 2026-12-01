import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from g733battery.core.migration import import_data  # noqa: E402


class ImportDataTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.dest = self.root / "store"

    def tearDown(self):
        self._tmp.cleanup()

    def _make(self, name: str, files: dict[str, str], age_s: float = 0) -> Path:
        d = self.root / name
        d.mkdir()
        t = time.time() - age_s
        for fname, text in files.items():
            (d / fname).write_text(text, "utf-8")
            os.utime(d / fname, (t, t))
        return d

    def test_copies_everything_from_the_other_install(self):
        exe = self._make("exe", {"settings.json": "{}", "history.csv": "h", "calibration.json": "{}"})
        self.assertEqual(import_data(self.dest, [exe]), exe)
        self.assertEqual((self.dest / "history.csv").read_text("utf-8"), "h")
        self.assertTrue((exe / "history.csv").exists())          # el original no se toca

    def test_does_nothing_if_destination_already_has_data(self):
        exe = self._make("exe", {"history.csv": "viejo"})
        self.dest.mkdir()
        (self.dest / "settings.json").write_text("{}", "utf-8")
        self.assertIsNone(import_data(self.dest, [exe]))
        self.assertFalse((self.dest / "history.csv").exists())

    def test_picks_the_most_recent_source_and_skips_empty_ones(self):
        old = self._make("old", {"history.csv": "viejo"}, age_s=86400)
        new = self._make("new", {"history.csv": "nuevo"})
        empty = self._make("empty", {})
        self.assertEqual(import_data(self.dest, [empty, old, new]), new)
        self.assertEqual((self.dest / "history.csv").read_text("utf-8"), "nuevo")

    def test_no_sources(self):
        self.assertIsNone(import_data(self.dest, [self.root / "no-existe"]))
        self.assertFalse(self.dest.exists())


if __name__ == "__main__":
    unittest.main()
