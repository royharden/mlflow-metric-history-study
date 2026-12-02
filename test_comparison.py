"""Actual pinned SQLite persistence, validation and a numerical negative control."""

import unittest

from run_comparison import ERROR, run


class IntegrationTests(unittest.TestCase):
    def test_exact_report_independent_stores(self):
        expected = '{"baseline":[0.5,0.75],"candidate":[0.5,1.0],"final_delta":0.25}\n'
        for _ in range(2):
            self.assertEqual(run(), (0, expected, ""))

    def test_reject_before_output(self):
        for case in ("duplicate", "missing", "nonfinite", "invalid-key", "cross-run", "delta"):
            with self.subTest(case=case):
                self.assertEqual(run(case), (1, "", ERROR))

    def test_baseline_step_one_mutant_is_killed(self):
        self.assertEqual(run("mutant"), (1, "", ERROR))


if __name__ == "__main__":
    unittest.main()
