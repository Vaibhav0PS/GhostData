"""Unit tests for request classification and model integration."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

# Add code directory to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "code"))

from classifier import ClassificationResult, RequestClassifier
from models import ModelClient, ModelUsage
from questions import build_request_intent_question


class TestQuestions(unittest.TestCase):
    """Tests for TypeSafe question schema."""

    def test_question_schema(self) -> None:
        q = build_request_intent_question()
        self.assertEqual(q.type, "choice")
        self.assertIn("DELETION", q.criteria)
        self.assertIn("ACCESS", q.criteria)
        self.assertIn("CORRECTION", q.criteria)
        self.assertIn("EXPORT", q.criteria)
        self.assertIn("MARKETING_OPT_OUT", q.criteria)
        self.assertIn("SUPPORT", q.criteria)
        self.assertIn("OTHER", q.criteria)


class TestModelClientAndCache(unittest.TestCase):
    """Tests for ModelClient caching and usage metrics."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.cache_file = Path(self.temp_dir.name) / "test_cache.json"
        self.client = ModelClient(cache_path=str(self.cache_file))

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_cache_hit_and_token_tracking(self) -> None:
        txt = "Please permanently delete the account associated with this email address."
        res1 = self.client.classify_request(txt)
        self.assertEqual(res1["choice"], "DELETION")
        self.assertEqual(self.client.usage.calls_count, 0)
        self.assertEqual(self.client.usage.cache_hits, 0)

        # Second call with identical text should hit cache
        res2 = self.client.classify_request(txt)
        self.assertEqual(res2["choice"], "DELETION")
        self.assertEqual(self.client.usage.calls_count, 0)
        self.assertEqual(self.client.usage.cache_hits, 1)

    def test_usage_summary(self) -> None:
        txt = "Please erase my profile and account."
        self.client.classify_request(txt)
        summary = self.client.get_usage_summary(total_requests=10)
        self.assertEqual(summary["model_call_counts"], 0)
        self.assertEqual(summary["offline_calls"], 1)
        self.assertEqual(summary["total_tokens"], 0)
        self.assertEqual(summary["average_tokens_per_request"], 0)


class TestRequestClassifier(unittest.TestCase):
    """Tests for end-to-end request classification."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.cache_file = Path(self.temp_dir.name) / "test_cache.json"
        self.client = ModelClient(cache_path=str(self.cache_file))
        self.classifier = RequestClassifier(model_client=self.client)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_multilingual_deletion_templates(self) -> None:
        templates = [
            ("Portuguese", "Solicito a exclusão permanente da conta associada a este e-mail. Verifiquem os identificadores."),
            ("Korean", "이 이메일 주소에 연결된 계정의 영구 삭제를 요청합니다. 개인정보 처리 절차에 따라 확인해 주세요."),
            ("Spanish", "Solicito la eliminación permanente de la cuenta asociada a este correo. Revisen los identificadores."),
            ("Japanese", "このメールアドレスに関連するアカウントの完全な削除を依頼します。 プライバシー手続きに従い確認してください。"),
            ("French", "Je demande la suppression définitive du compte associé à cette adresse e-mail. Merci de confirmer."),
        ]
        for lang, text in templates:
            res = self.classifier.classify(text)
            self.assertTrue(res.is_deletion, f"Failed for {lang}")
            self.assertEqual(res.intent, "DELETION")
            self.assertFalse(res.needs_review)

    def test_non_deletion_categories(self) -> None:
        cases = [
            ("The mobile number on my profile is out of date. Please replace it with the new one and leave the account active.", "CORRECTION"),
            ("Please stop the promotional emails. I still need the account and my order history, so I am not asking for deletion.", "MARKETING_OPT_OUT"),
            ("I'd like to download my account information in a portable format. Please keep the account as it is.", "EXPORT"),
            ("I can't access my profile and need help resetting the login. Do not close the account.", "SUPPORT"),
            ("My surname is misspelled on the account. Can you correct it without removing any of my records?", "CORRECTION"),
            ("Please remove me from marketing lists only. I still want receipts and service messages for this account.", "MARKETING_OPT_OUT"),
            ("Can you tell me what personal information you hold about me? This is an information request, not a request to erase it.", "ACCESS"),
            ("I need a copy of last year's invoices for my records. Please leave my profile and purchase history in place.", "EXPORT"),
            ("Please change the email address used for this account. I want to continue using the service.", "CORRECTION"),
            ("Could you send me a copy of the information held on my account? I still use it, so please don't delete or change anything.", "ACCESS"),
        ]
        for text, expected_category in cases:
            res = self.classifier.classify(text)
            self.assertFalse(res.is_deletion, f"Should be non-deletion: {text}")
            self.assertEqual(res.intent, "NON_DELETION")
            self.assertEqual(res.category, expected_category)
            self.assertFalse(res.needs_review)

    def test_all_32_sample_requests_are_deletion(self) -> None:
        import pandas as pd
        df_samples = pd.read_csv("dataset/sample_deletion_requests.csv")
        for _, row in df_samples.iterrows():
            res = self.classifier.classify(row["request_text"], case_id=row["case_id"])
            self.assertTrue(res.is_deletion, f"Sample case {row['case_id']} failed classification")
            self.assertEqual(res.intent, "DELETION")


if __name__ == "__main__":
    unittest.main()
