#!/usr/bin/env python3
"""Smoke test script for real TypeSafe Jev API integration.

Bypasses all local caches and offline fallback classifiers to verify
genuine live connectivity to the TypeSafe Decision Model API.
Uses a synthetic prompt containing zero customer or personal information.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# Ensure code directory is accessible
REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "code"))

try:
    from dotenv import load_dotenv
    env_file = REPO_ROOT / ".env"
    if env_file.exists():
        load_dotenv(dotenv_path=env_file)
    else:
        load_dotenv()
except ImportError:
    pass

from questions import REQUEST_INTENT_CRITERIA, build_request_intent_question


def redact_secrets(text: str, secret: str) -> str:
    """Redacts any occurrence of the secret key from error messages."""
    if secret and len(secret) > 4:
        return text.replace(secret, "[REDACTED_API_KEY]")
    return text


def run_smoke_test() -> int:
    print("=" * 65)
    print("TYPESAFE JEV API SMOKE TEST (Ghost Data Still Exists)")
    print("=" * 65)

    # 1. Check API Key presence
    api_key = os.environ.get("TYPESAFE_API_KEY", "").strip()
    if not api_key:
        print("[ERROR] TYPESAFE_API_KEY is not set.")
        print("        Please provide your key in the environment or a root .env file:")
        print("        TYPESAFE_API_KEY=your_key_here")
        print("=" * 65)
        return 1

    masked_prefix = api_key[:4] + "..." if len(api_key) > 4 else "..."
    print(f"[1/4] Found TYPESAFE_API_KEY in environment ({masked_prefix}).")

    # 2. Import SDK
    try:
        from typesafe_sdk import (
            TypeSafeClient,
            SystemOneResponse,
            TypeSafeAuthenticationError,
            TypeSafeAPIError,
            TypeSafeAPIConnectionError,
        )
    except ImportError as e:
        print(f"[ERROR] Failed to import typesafe_sdk: {e}")
        print("        Ensure 'typesafe_sdk>=0.7.0' is installed.")
        print("=" * 65)
        return 2

    # 3. Prepare synthetic test payload (ZERO customer or personal data)
    synthetic_prompt = "Please permanently delete my user account and erase all associated personal profile records."
    print(f"[2/4] Prepared synthetic request payload (Length: {len(synthetic_prompt)} chars).")
    print(f"      Text: \"{synthetic_prompt}\"")

    # 4. Build Choice question
    question = build_request_intent_question()
    print(f"[3/4] Initialized TypeSafe Choice question with {len(REQUEST_INTENT_CRITERIA)} criteria.")

    # 5. Dispatch LIVE API request (bypassing cache and offline fallback)
    print("[4/4] Sending live request to TypeSafe System One API (bypassing all caches)...")
    try:
        client = TypeSafeClient(api_key=api_key)
        response = client.system_one(
            state={"request_text": synthetic_prompt},
            questions={"intent": question},
        )
    except TypeSafeAuthenticationError as e:
        safe_msg = redact_secrets(str(e), api_key)
        print(f"[ERROR] Authentication failed (401 Unauthorized): {safe_msg}")
        print("        Please verify that your TYPESAFE_API_KEY is active and valid.")
        print("=" * 65)
        return 3
    except TypeSafeAPIConnectionError as e:
        safe_msg = redact_secrets(str(e), api_key)
        print(f"[ERROR] Network connection error to TypeSafe API: {safe_msg}")
        print("=" * 65)
        return 4
    except TypeSafeAPIError as e:
        safe_msg = redact_secrets(str(e), api_key)
        print(f"[ERROR] TypeSafe API returned an error: {safe_msg}")
        print("=" * 65)
        return 5
    except Exception as e:
        safe_msg = redact_secrets(str(e), api_key)
        print(f"[ERROR] Unexpected failure during live model call: {safe_msg}")
        print("=" * 65)
        return 6

    # 6. Validate genuine response structure
    if not isinstance(response, SystemOneResponse):
        print(f"[ERROR] Response is not an instance of SystemOneResponse (got {type(response)}).")
        print("=" * 65)
        return 7

    # Extract answer
    answer = None
    if hasattr(response, "answers") and response.answers:
        answer = response.answers.get("intent")
    if not answer and hasattr(response, "choices") and response.choices:
        answer = response.choices.get("intent")

    if not answer or not hasattr(answer, "choice"):
        print("[ERROR] API response did not contain an answer for 'intent'.")
        print(f"        Raw response content: {response}")
        print("=" * 65)
        return 8

    # Validate returned choice against known criteria
    if answer.choice not in REQUEST_INTENT_CRITERIA:
        print(f"[ERROR] Returned choice '{answer.choice}' is not in allowed criteria: {list(REQUEST_INTENT_CRITERIA.keys())}")
        print("=" * 65)
        return 9

    # Extract usage metrics
    in_tokens = getattr(response.usage, "input_tokens", None)
    out_tokens = getattr(response.usage, "output_tokens", None)
    try:
        req_id = response.request_id
    except Exception:
        req_id = "N/A"
    model_name = getattr(response, "model", None) or "unknown"

    print("=" * 65)
    print("LIVE SMOKE TEST RESULT: PASSED")
    print("=" * 65)
    print(f"  Live Calls Count: 1 (verified HTTP round-trip)")
    print(f"  API Request ID:   {req_id}")
    print(f"  Model Returned:   {model_name}")
    print(f"  Classified Choice:{answer.choice}")
    print(f"  Confidence:       {float(answer.confidence):.4f}")
    if hasattr(answer, "probabilities") and answer.probabilities:
        top_probs = sorted(answer.probabilities.items(), key=lambda x: x[1], reverse=True)[:3]
        top_str = ", ".join(f"{k}: {float(v):.3f}" for k, v in top_probs)
        print(f"  Top Probabilities:{top_str}")
    print(f"  Input Tokens:     {in_tokens}")
    print(f"  Output Tokens:    {out_tokens}")
    print("=" * 65)
    print("Verification Confirmed: Live TypeSafe Jev API integration is fully operational.")
    return 0


if __name__ == "__main__":
    sys.exit(run_smoke_test())
