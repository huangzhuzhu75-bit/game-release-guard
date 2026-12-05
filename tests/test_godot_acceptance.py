"""A matrix can authorize release only when every required observation passes."""
import unittest

from steam_release_guard.protection.godot.acceptance import summarize_matrix


class GodotAcceptanceSummaryTests(unittest.TestCase):
    def test_warm_failure_overrides_missing_cold_measurement(self):
        summary = summarize_matrix("PASS", "PASS", "FAIL", "NOT_VERIFIED")
        self.assertEqual(summary["status"], "FAIL")
        self.assertFalse(summary["release_ready"])
        self.assertEqual(summary["checks"]["cold_start"], "NOT_VERIFIED")

    def test_warm_pass_with_unknown_cold_is_not_a_pass(self):
        summary = summarize_matrix("PASS", "PASS", "PASS", "NOT_VERIFIED")
        self.assertEqual((summary["status"], summary["exit_code"]), ("NOT_VERIFIED", 3))
        self.assertFalse(summary["release_ready"])

    def test_functional_failure_and_all_pass(self):
        self.assertEqual(summarize_matrix("FAIL", "PASS", "PASS", "PASS")["exit_code"], 2)
        self.assertTrue(summarize_matrix("PASS", "PASS", "PASS", "PASS")["release_ready"])
