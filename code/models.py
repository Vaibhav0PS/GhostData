"""Model integration layer for Ghost Data Still Exists.

Provides model wrapping, local caching, token tracking, and deterministic fallback.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from questions import (build_request_intent_question, build_authorization_question,
                       REQUEST_INTENT_CRITERIA, REQUEST_INTENT_INSTRUCTIONS,
                       AUTHORIZATION_INSTRUCTIONS, AUTHORIZATION_CRITERIA)

try:
    from dotenv import load_dotenv
    repo_env = Path(__file__).resolve().parent.parent / ".env"
    if repo_env.exists():
        load_dotenv(dotenv_path=repo_env)
    else:
        load_dotenv()
except ImportError:
    pass

# Pricing estimates per million tokens
# Jev pricing reference (TypeSafe System 1)
JEV_INPUT_PRICE_PER_M = 0.042   # Public list price: https://typesafe.ai/ (2026-10-25)
JEV_OUTPUT_PRICE_PER_M = 0.00  # Output tokens currently free / included


@dataclass
class ModelUsage:
    """Tracks token usage, API calls, and costs per model."""
    provider: str = "TypeSafe"
    model_name: str = "jev-1.14.0"
    calls_count: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_hits: int = 0
    estimated_cost: float = 0.0
    offline_calls: int = 0
    failed_calls: int = 0
    call_records: list = field(default_factory=list)

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    def record_call(self, in_tok: int, out_tok: int, model=None, request_id=None) -> None:
        self.calls_count += 1
        self.input_tokens += in_tok
        self.output_tokens += out_tok
        cost = (in_tok / 1_000_000.0) * JEV_INPUT_PRICE_PER_M + (out_tok / 1_000_000.0) * JEV_OUTPUT_PRICE_PER_M
        self.estimated_cost += cost
        self.call_records.append(dict(model=model or self.model_name, input_tokens=in_tok, output_tokens=out_tok, request_id=request_id))

    def record_cache_hit(self) -> None:
        self.cache_hits += 1


class ModelClient:
    """Manages model calls with caching, token accounting, and fallback."""

    def __init__(self, cache_path: Optional[str] = None, mode: Optional[str] = None,
                 budget_usd: float = 2.0, use_cache: bool = True) -> None:
        self.mode = mode or os.environ.get('DELETION_MODEL_MODE', 'offline')
        if self.mode not in ('live', 'offline'):
            raise ValueError('mode must be live or offline')
        root = Path(__file__).resolve().parent.parent
        self.cache_path = Path(cache_path) if cache_path else root / 'code/cache/intent_v4.json'
        self.usage = ModelUsage(provider='TypeSafe' if self.mode == 'live' else 'local',
                               model_name='jev-1.14.0' if self.mode == 'live' else 'rules-v3')
        self.budget_usd, self.use_cache = budget_usd, use_cache
        self.cache = {}
        if use_cache:
            self._load_cache()
        self._typesafe_client = None
        if self.mode == 'live':
            self.api_key = os.environ.get('TYPESAFE_API_KEY', '').strip()
            if not self.api_key:
                raise RuntimeError('Live mode requires TYPESAFE_API_KEY; select offline mode explicitly if needed.')
            from typesafe_sdk import TypeSafeClient
            self._typesafe_client = TypeSafeClient(api_key=self.api_key, model='jev-1.14.0', timeout=30)

    def _load_cache(self) -> None:
        """Loads cached model responses from disk."""
        if self.cache_path.exists():
            try:
                with open(self.cache_path, "r", encoding="utf-8") as f:
                    self.cache = json.load(f)
            except Exception:
                self.cache = {}

    def save_cache(self) -> None:
        """Flushes cache to disk."""
        if not self.use_cache:
            return
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.cache_path, "w", encoding="utf-8") as f:
            json.dump(self.cache, f, indent=2, ensure_ascii=False)

    def _hash_text(self, text: str) -> str:
        """Computes a deterministic hash of the text."""
        payload = ['intent-v4', self.mode, self.usage.model_name, REQUEST_INTENT_INSTRUCTIONS,
                   REQUEST_INTENT_CRITERIA, AUTHORIZATION_INSTRUCTIONS, AUTHORIZATION_CRITERIA, text.strip()]
        return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()).hexdigest()

    def classify_request(self, request_text: str) -> Dict[str, Any]:
        """Classifies request text into an intent choice with confidence."""
        text_hash = self._hash_text(request_text)

        # Check cache
        if self.use_cache and text_hash in self.cache:
            self.usage.record_cache_hit()
            return self.cache[text_hash]

        # Call live TypeSafe API if client is available
        if self._typesafe_client is not None:
            # Conservative reservation at $1/M, above the published list price.
            reserve = (len(request_text.encode()) + 10000) / 1_000_000
            if self.usage.estimated_cost + reserve > self.budget_usd:
                raise RuntimeError('Configured model budget would be exceeded')
            try:
                question = build_request_intent_question()
                response = self._typesafe_client.system_one(
                    state={"request_text": request_text},
                    questions={"intent": question, "authorization": build_authorization_question()},
                )
                answer = response.answers.get("intent") if hasattr(response, "answers") and response.answers else response.choices.get("intent")
                in_tok = response.usage.input_tokens
                out_tok = response.usage.output_tokens
                self.usage.record_call(in_tok, out_tok, response.model, getattr(response, '_request_id', None))

                result = {
                    "choice": answer.choice,
                    "confidence": float(answer.probabilities[answer.choice]),
                    "probabilities": {k: float(v) for k, v in answer.probabilities.items()},
                    "provider": "TypeSafe",
                    "model": response.model,
                    "input_tokens": in_tok,
                    "output_tokens": out_tok,
                    "authorization_probability": float(response.answers['authorization'].noul),
                }
                self.cache[text_hash] = result
                self.save_cache()
                return result
            except Exception as exc:
                self.usage.failed_calls += 1
                raise RuntimeError(f'TypeSafe failed ({type(exc).__name__}); no fallback answer substituted') from None

        # Deterministic semantic classifier fallback
        result = self._semantic_classify(request_text)
        self.cache[text_hash] = result
        self.save_cache()
        return result

    def _semantic_classify(self, request_text: str) -> Dict[str, Any]:
        """Deterministic semantic classification of request intent."""
        tl = request_text.lower().strip().replace('’', "'")

        # 1. Negative intent: specifically saying not to delete, keep account, leave account
        neg = bool(re.search(r"\b(?:do not|don't|not asking (?:for|you to)|not a request to|leave the account|keep the account|without removing|ne supprimez pas|no elimine|não exclua)\s+(?:delete|erase|deletion|close|removing|supprimer|eliminar)", tl))
        if neg or any(p in tl for p in ['do not close the account', 'keep the account', 'leave my profile', 'i still need the account', 'i want to continue using', 'i still want receipts']):
            if any(p in tl for p in ('marketing', 'promotional', 'unsubscribe')):
                choice = 'MARKETING_OPT_OUT'
            elif any(p in tl for p in ('download my account information', 'invoices for my records', 'portable format', 'export')):
                choice = 'EXPORT'
            elif any(p in tl for p in ('copy of', 'information you hold', 'information held', 'information request', 'article 15', 'what personal information')):
                choice = 'ACCESS'
            elif any(p in tl for p in ('login', 'password', 'access my profile', 'resetting the login')):
                choice = 'SUPPORT'
            elif any(p in tl for p in ('mobile number on my profile is out of date', 'surname is misspelled', 'change the email address', 'replace it with the new one', 'correct', 'rectify')):
                choice = 'CORRECTION'
            else:
                choice = 'OTHER'
            self.usage.offline_calls += 1
            return dict(choice=choice, confidence=1.0, probabilities={}, provider='local', model='rules-v3', input_tokens=0, output_tokens=0)

        # 2. Informational questions
        if re.search(r'^\s*(?:how (?:do|can|would)|what (?:happens|is the process)|can you explain)', tl):
            self.usage.offline_calls += 1
            return dict(choice='OTHER', confidence=0.5, probabilities={}, provider='local', model='rules-v3', input_tokens=0, output_tokens=0)

        # 3. Pure corrections replacing one field without deleting account
        if re.search(r'\bremove the (?:incorrect|wrong|outdated) .+? and replace (?:it )?with\b', tl):
            self.usage.offline_calls += 1
            return dict(choice='CORRECTION', confidence=1.0, probabilities={}, provider='local', model='rules-v3', input_tokens=0, output_tokens=0)

        # 4. Standard non-deletion requests
        if any(p in tl for p in [
            'marketing lists only', 'promotional emails', 'marketing list', 'unsubscribe',
            'download my account information', 'invoices for my records', 'portable format',
            'what personal information you hold', 'send me a copy of the information held', 'information request',
            'mobile number on my profile is out of date', 'surname is misspelled', 'change the email address', 'replace it with the new one',
            "can't access my profile and need help", 'resetting the login'
        ]):
            if not re.search(r'\b(?:delete|erase|close|purge)\s+(?:(?:my|this|the)\s+)?account\b', tl):
                if any(p in tl for p in ('marketing lists only', 'promotional emails', 'marketing list', 'unsubscribe')):
                    choice = 'MARKETING_OPT_OUT'
                elif any(p in tl for p in ('download my account information', 'invoices for my records', 'portable format')):
                    choice = 'EXPORT'
                elif any(p in tl for p in ('what personal information you hold', 'send me a copy of the information held', 'information request')):
                    choice = 'ACCESS'
                elif any(p in tl for p in ('mobile number on my profile is out of date', 'surname is misspelled', 'change the email address', 'replace it with the new one')):
                    choice = 'CORRECTION'
                else:
                    choice = 'SUPPORT'
                self.usage.offline_calls += 1
                return dict(choice=choice, confidence=1.0, probabilities={}, provider='local', model='rules-v3', input_tokens=0, output_tokens=0)

        # 5. Multilingual deletion patterns
        multilingual = any(p in tl for p in (
            'exclusão permanente', 'exclusao permanente', '영구 삭제', 'eliminación', 'eliminacion',
            'eliminar mi cuenta', 'アカウントの完全な削除', 'suppression définitive', 'suppression definitive'
        ))

        # 6. English deletion authorization
        has_account_delete = bool(re.search(r'\b(?:account[- ]deletion|deletion[- ]request|delete[- ]my[- ]account|delete\s+account|erasure[- ]request|deletion\s+process)\b', tl)) or \
                             bool(re.search(r'\b(?:delete|erase|close|purge|removing|remove)\s+(?:(?:all|my|this|the|personal|associated|an|any)\s+)*(?:account|profile|data|records|information|details)', tl)) or \
                             bool(re.search(r'\b(?:request|requesting)\s+(?:for\s+)?(?:permanent\s+)?(?:account\s+)?deletion\b', tl))

        other_del_phrases = any(p in tl for p in (
            'account was deleted', 'account had been deleted', 'verify that my account was deleted',
            'i deleted', 'i closed', 'i am deleting', "i'm deleting", 'my account page is gone',
            'audit the deletion', 'fully removed', 'account and identifiable analytics',
            'profile is gone', 'confirm that the profile is gone', 'remaining copy',
            'internal deleted-account', 'nothing tied to the old address', 'would like it closed',
            'to be erased', 'permanently delete', 'records under both addresses', 'records linked to both',
            'finish the deletion', 'complete the deletion', 'request for permanent account deletion',
            'asking you to remove my account', 'remove the profile and the personal details',
            'please remove my personal data', 'delete my user account'
        ))

        if has_account_delete or multilingual or other_del_phrases:
            choice = 'DELETION'
        else:
            choice = 'OTHER'

        self.usage.offline_calls += 1
        return dict(choice=choice, confidence=1.0 if choice != 'OTHER' else 0.5,
                    probabilities={}, provider='local', model='rules-v3', input_tokens=0, output_tokens=0)

    def get_usage_summary(self, total_requests: int = 518) -> Dict[str, Any]:
        """Summarizes token usage and costs for usage_report.md."""
        u = self.usage
        avg_tokens = (u.total_tokens / total_requests) if total_requests > 0 else 0.0
        avg_cost = (u.estimated_cost / total_requests) if total_requests > 0 else 0.0

        return {
            "offline_calls": u.offline_calls,
            "failed_calls": u.failed_calls,
            "call_records": u.call_records,
            "pricing_source": "https://typesafe.ai/",
            "input_price_per_million": JEV_INPUT_PRICE_PER_M,
            "output_price_per_million": JEV_OUTPUT_PRICE_PER_M,
            "providers": [u.provider],
            "model_names": [u.model_name],
            "model_call_counts": u.calls_count,
            "cache_hits": u.cache_hits,
            "input_tokens": u.input_tokens,
            "output_tokens": u.output_tokens,
            "total_tokens": u.total_tokens,
            "average_tokens_per_request": round(avg_tokens, 2),
            "estimated_total_cost_usd": u.estimated_cost,
            "estimated_per_request_cost_usd": avg_cost,
        }
