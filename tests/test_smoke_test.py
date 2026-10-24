"""Unit tests for the Jev smoke test script."""

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(REPO_ROOT / "code"))

import jev_smoke_test


class TestJevSmokeTest(unittest.TestCase):
    """Verifies smoke test failure gates and validation."""

    def test_missing_api_key_exits_with_code_1(self):
        """Smoke test must fail cleanly with code 1 when TYPESAFE_API_KEY is unset."""
        with patch.dict(os.environ, {}, clear=True):
            exit_code = jev_smoke_test.run_smoke_test()
            self.assertEqual(exit_code, 1)

    def test_mocked_live_success_returns_0(self):
        """Smoke test must return 0 and validate payload when API returns authentic response."""
        from typesafe_sdk import ChoiceAnswer, SystemOneResponse, Usage

        mock_answer = ChoiceAnswer(
            type="choice",
            choice="DELETION",
            confidence=0.985,
            probabilities={"DELETION": 0.985, "ACCESS": 0.005, "OTHER": 0.010},
        )
        mock_response = SystemOneResponse(
            model="jev-1.14.0",
            usage=Usage(input_tokens=148, output_tokens=16),
            answers={"intent": mock_answer},
            request_id="req_test_12345",
        )

        with patch.dict(os.environ, {"TYPESAFE_API_KEY": "test_key_abc123"}):
            with patch("typesafe_sdk.TypeSafeClient") as MockClient:
                mock_instance = MagicMock()
                mock_instance.system_one.return_value = mock_response
                MockClient.return_value = mock_instance

                exit_code = jev_smoke_test.run_smoke_test()
                self.assertEqual(exit_code, 0)
                mock_instance.system_one.assert_called_once()


if __name__ == "__main__":
    unittest.main()
