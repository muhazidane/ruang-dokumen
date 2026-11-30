import contextlib
import io
import unittest
from unittest.mock import patch

import evaluate_16c


class AfterComparisonTests(unittest.TestCase):
    def test_fixed_regressions_dan_metrics_tidak_tertukar(self):
        before = {"cases": [{"id": "A", "score": {"passed": False}}, {"id": "B", "score": {"passed": True}}], "metrics": {"total_pass_rate": 0.5}}
        after = {"cases": [{"id": "A", "score": {"passed": True}}, {"id": "B", "score": {"passed": False}}], "metrics": {"total_pass_rate": 0.5}}
        compared = evaluate_16c.compare(before, after)
        self.assertEqual(compared["fixed_cases"], ["A"])
        self.assertEqual(compared["regressions"], ["B"])

    def test_kasus_hilang_atau_duplikat_ditolak(self):
        before = {"cases": [{"id": "A", "score": {"passed": True}}], "metrics": {}}
        with self.assertRaises(ValueError):
            evaluate_16c.compare(before, {"cases": [], "metrics": {}})
        with self.assertRaises(ValueError):
            evaluate_16c.compare(before, {"cases": before["cases"] * 2, "metrics": {}})

    def test_output_before_ditolak_sebelum_membuka_database(self):
        with patch("evaluate_16c.baseline.rag_chat.buka_collection") as opened, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(evaluate_16c.main(["--output", str(evaluate_16c.ROOT / "evaluation_v2_result_16b.json")]), 2)
        opened.assert_not_called()


if __name__ == "__main__":
    unittest.main()
