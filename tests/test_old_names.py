"""Gli import con i vecchi nomi (prima dello spostamento in amazon/ e video/) devono funzionare."""
import importlib
import subprocess
import sys
import unittest

from amazon_search import _NEW


class OldNamesTest(unittest.TestCase):
    def test_every_old_name_is_the_new_module(self):
        for old, sub in _NEW.items():
            a = importlib.import_module(f"amazon_search.{old}")
            b = importlib.import_module(f"amazon_search.{sub}.{old}")
            self.assertIs(a, b, old)
            self.assertEqual(a.__spec__.name, f"amazon_search.{sub}.{old}")

    def test_from_import_with_old_name(self):
        from amazon_search import pipeline, video_review  # noqa: F401
        from amazon_search.video_discovery import discover  # noqa: F401

    def test_python_dash_m_with_old_name(self):
        r = subprocess.run([sys.executable, "-m", "amazon_search.report"],
                           capture_output=True, text=True, timeout=120)
        self.assertIn("uso:", r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
