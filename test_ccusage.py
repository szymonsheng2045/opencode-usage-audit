import json
from pathlib import Path
import subprocess
import sys
import unittest
from check_ccusage import SAMPLE, inspect, unique


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.doc = json.loads(SAMPLE.read_bytes())
        self.days = self.doc["daily"]
        self.totals = self.doc["totals"]

    def run_pipe(self):
        return subprocess.run(
            [sys.executable, str(Path(__file__).with_name("check_ccusage.py")), "-"],
            input=json.dumps(self.doc), capture_output=True, text=True)

    def test_fixture(self):
        totals, gaps, flag = inspect(self.doc)
        self.assertEqual(totals[-1], 229745)
        self.assertEqual(list(gaps.values()), [6633, 9259])
        self.assertTrue(flag)
        self.assertEqual(self.run_pipe().returncode, 1)

    def test_clean_and_missing_pricing(self):
        for row, count in zip(self.days, [6633, 9259]):
            row["outputTokens"] += count
        self.totals["outputTokens"] += 15892
        self.assertEqual(self.run_pipe().returncode, 1)
        self.totals.pop("unpricedModels")
        for day in self.days:
            day.pop("modelBreakdowns")
        self.assertEqual(self.run_pipe().returncode, 0)

    def test_offsetting_gaps(self):
        self.days[0]["inputTokens"] += 15892
        self.totals["inputTokens"] += 15892
        _, gaps, _ = inspect(self.doc)
        self.assertEqual(sum(gaps.values()), 0)
        self.assertTrue(any(gaps.values()))
        self.assertIn("REVIEW", self.run_pipe().stdout)

    def test_invalid(self):
        for invalid in (False, None, 1.0, "1", -1):
            self.days[0]["inputTokens"] = invalid
            with self.assertRaises(ValueError):
                inspect(self.doc)
        for invalid in (None, {}, [], {"daily": []}):
            with self.assertRaises(ValueError):
                inspect(invalid)

    def test_duplicate(self):
        self.days[1]["date"] = self.days[0]["date"]
        with self.assertRaisesRegex(ValueError, "Duplicate day"):
            inspect(self.doc)
        with self.assertRaises(ValueError):
            json.loads('{"a": 1, "a": 2}', object_pairs_hook=unique)

    def test_mismatch_privacy(self):
        self.totals["totalTokens"] += 1
        self.doc["private"] = "private-content"
        result = self.run_pipe()
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("private-content", result.stdout + result.stderr)
