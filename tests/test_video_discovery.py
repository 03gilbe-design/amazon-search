import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from amazon_search.video.video_discovery import discover


class VideoDiscoveryTest(unittest.TestCase):
    def test_links_original_evidence_and_resumes_only_incomplete_windows(self):
        video = "abcdefghijk"
        caption = "The camera starts recording seven seconds after impact."
        candidate = {
            "criterion": "Ritardo di avvio", "detail": "Ritardo di sette secondi",
            "scenario": "Urto in sosta", "consequence": "Rischio di perdere l'urto",
            "next_check": "Misurare il ritardo su più urti", "basis": "reported_test",
            "model_mention": None, "evidence_rows": [0],
        }
        with tempfile.TemporaryDirectory() as tmp:
            archive, output = (Path(tmp) / name for name in ("source.json", "report.json"))
            archive.write_text(json.dumps({video: [{"t": 42.8, "text": caption}]}))
            args = (archive, output, "Registrare un urto in sosta", (), 0, 1)

            bad = {**candidate, "evidence_rows": [7]}
            report = discover(*args, Mock(return_value=json.dumps({"findings": [bad]})))
            self.assertEqual(report["findings"], [])
            self.assertEqual(next(iter(report["windows"].values()))["status"], "rejected")

            model = Mock(side_effect=[json.dumps({"findings": [candidate]}), '{"supported":[0]}'])
            report = discover(*args, model)
            self.assertEqual(report["findings"][0]["evidence"], [{"second": 42.8, "caption": caption}])
            self.assertEqual(report["findings"][0]["variant_resolution"], "unresolved")
            self.assertIn(caption, model.call_args.args[0])

            cached_model = Mock(side_effect=AssertionError("processed window called the model again"))
            self.assertEqual(discover(*args, cached_model), report)
