"""Request classification module for Ghost Data Still Exists.

Determines whether a user request authorizes account and personal data deletion
under applicable deletion policies (e.g. GDPR Art. 17 / CCPA), or represents a
non-deletion request (access, rectification, export, marketing opt-out) yielding
NOT_APPLICABLE.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from models import ModelClient


@dataclass
class ClassificationResult:
    """Structured decision outcome for a request."""
    is_deletion: bool
    intent: str               # "DELETION" or "NON_DELETION"
    category: str             # "DELETION", "ACCESS", "CORRECTION", "EXPORT", "MARKETING_OPT_OUT", "SUPPORT", "OTHER"
    confidence: float
    needs_review: bool = False
    reason: str = ""


class RequestClassifier:
    """Classifies user request text into deletion authorization vs non-deletion."""

    CONFIDENCE_THRESHOLD = 0.85

    def __init__(self, model_client: Optional[ModelClient] = None) -> None:
        self.model_client = model_client or ModelClient()

    def classify(self, request_text: str, case_id: Optional[str] = None) -> ClassificationResult:
        """Classifies a single request text.

        Args:
            request_text: Verbatim request string submitted by the user.
            case_id: Optional identifier for logging and tracking.

        Returns:
            ClassificationResult containing decision, confidence, and review flags.
        """
        raw_result = self.model_client.classify_request(request_text)
        choice = raw_result.get("choice", "OTHER")
        confidence = float(raw_result.get("confidence", 0.0))

        authorization = raw_result.get('authorization_probability')
        is_deletion = (choice == "DELETION") if authorization is None else authorization >= 0.8
        intent = "DELETION" if is_deletion else "NON_DELETION"

        needs_review = confidence < self.CONFIDENCE_THRESHOLD if authorization is None else 0.2 < authorization < 0.8
        reason = f"Classified as {choice} with confidence {confidence:.2f}"

        return ClassificationResult(
            is_deletion=is_deletion,
            intent=intent,
            category=choice,
            confidence=confidence,
            needs_review=needs_review,
            reason=reason,
        )

    def classify_all(self, requests: List[Dict[str, str]]) -> Dict[str, ClassificationResult]:
        """Classifies a collection of request rows.

        Args:
            requests: List of request dictionaries containing 'case_id' and 'request_text'.

        Returns:
            Dictionary mapping case_id to its ClassificationResult.
        """
        results: Dict[str, ClassificationResult] = {}
        for req in requests:
            cid = req["case_id"]
            txt = req["request_text"]
            results[cid] = self.classify(txt, case_id=cid)
        return results
