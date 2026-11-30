"""Unit tests for run_verification_loop -- the verification loop's orchestration (steps 4-5)."""

import unittest
from unittest.mock import patch

from verify.loop import run_verification_loop


def _claim(n: str) -> dict:
    return {"claim": f"claim {n}", "url": f"https://example.com/{n}", "quote": f"quote {n}"}


class TestRunVerificationLoop(unittest.TestCase):
    """Covers: no failures (no feedback round), some failures fully fixed, failures that stay
    rejected after feedback, and the hard rule that the writer is never called a third time."""

    @patch("verify.loop.verify_claim")
    @patch("verify.loop.check_quote")
    @patch("verify.loop.write_claims")
    def test_all_pass_round_1_no_feedback_round(self, mock_write, mock_check, mock_verify):
        mock_write.return_value = [_claim("a"), _claim("b")]
        mock_check.return_value = {"result": "supported", "paragraph": "p"}
        mock_verify.return_value = "supports"

        result = run_verification_loop("brief text")

        self.assertEqual(len(result["accepted"]), 2)
        self.assertEqual(result["rejected"], [])
        self.assertEqual(result["precision"], 1.0)
        self.assertEqual(result["round1_count"], 2)
        self.assertEqual(result["round2_count"], 0)
        mock_write.assert_called_once_with("brief text")

    @patch("verify.loop.verify_claim")
    @patch("verify.loop.check_quote")
    @patch("verify.loop.write_claims")
    def test_round_1_failures_all_fixed_by_feedback_round(self, mock_write, mock_check, mock_verify):
        # Round 1: "a" passes both steps; "b" has a dead URL; "c" passes step 2 but the verifier
        # contradicts it. Round 2 (feedback) replaces "b" and "c" with claims that both pass.
        mock_write.side_effect = [
            [_claim("a"), _claim("b"), _claim("c")],
            [_claim("b-fixed"), _claim("c-fixed")],
        ]

        def check_side_effect(url, quote):
            if "b" in url and "fixed" not in url:
                return {"result": "dead_url", "reason": "HTTP 404"}
            return {"result": "supported", "paragraph": "p"}

        def verify_side_effect(claim, paragraph):
            if claim == "claim c":
                return "contradicts"
            return "supports"

        mock_check.side_effect = check_side_effect
        mock_verify.side_effect = verify_side_effect

        result = run_verification_loop("brief text")

        self.assertEqual(len(result["accepted"]), 3)  # a (round 1) + b-fixed, c-fixed (round 2)
        self.assertEqual(result["rejected"], [])
        self.assertEqual(result["precision"], 1.0)
        self.assertEqual(result["round1_count"], 3)
        self.assertEqual(result["round2_count"], 2)
        self.assertEqual(mock_write.call_count, 2)
        # The feedback round must have been told why "b" and "c" failed.
        feedback_arg = mock_write.call_args_list[1].kwargs.get("feedback") or mock_write.call_args_list[1][0][1]
        self.assertEqual({f["claim"] for f in feedback_arg}, {"claim b", "claim c"})

    @patch("verify.loop.verify_claim")
    @patch("verify.loop.check_quote")
    @patch("verify.loop.write_claims")
    def test_some_claims_still_rejected_after_feedback_round(self, mock_write, mock_check, mock_verify):
        mock_write.side_effect = [
            [_claim("a"), _claim("b")],
            [_claim("b-retry")],  # the writer's one replacement attempt for "b"
        ]
        mock_check.return_value = {"result": "supported", "paragraph": "p"}

        def verify_side_effect(claim, paragraph):
            return "contradicts" if "b" in claim else "supports"

        mock_verify.side_effect = verify_side_effect

        result = run_verification_loop("brief text")

        self.assertEqual(len(result["accepted"]), 1)  # "a" only
        self.assertEqual(len(result["rejected"]), 1)  # "b-retry" still contradicted
        self.assertEqual(result["rejected"][0]["reason"], "verifier_contradicts")
        self.assertLess(result["precision"], 1.0)
        self.assertEqual(result["precision"], 0.5)

    @patch("verify.loop.verify_claim")
    @patch("verify.loop.check_quote")
    @patch("verify.loop.write_claims")
    def test_writer_is_never_called_a_third_time(self, mock_write, mock_check, mock_verify):
        mock_write.side_effect = [
            [_claim("a")],
            [_claim("a-retry")],
        ]
        mock_check.return_value = {"result": "quote_not_found"}

        result = run_verification_loop("brief text")

        self.assertEqual(mock_write.call_count, 2)
        self.assertEqual(len(result["rejected"]), 1)
        self.assertEqual(result["rejected"][0]["reason"], "quote_not_found")
        mock_verify.assert_not_called()  # step 2 never passed, so step 3 never runs


if __name__ == "__main__":
    unittest.main()
