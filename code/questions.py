"""TypeSafe Jev question definitions for request classification."""

from typing import Dict
from typesafe_sdk import Choice

REQUEST_INTENT_INSTRUCTIONS: str = (
    "What is the primary action requested by the user regarding their personal account and data?"
)

REQUEST_INTENT_CRITERIA: Dict[str, str] = {
    "DELETION": (
        "The user explicitly asks to erase, delete, purge, or permanently remove their account "
        "or personal data (Right to be Forgotten / Article 17 GDPR / CCPA deletion)."
    ),
    "ACCESS": (
        "The user asks for a copy of their personal data or an explanation of what personal data "
        "is held, without asking for deletion."
    ),
    "CORRECTION": (
        "The user asks to update, correct, or rectify personal details (such as phone number, "
        "email address, or name spelling) while keeping the account active."
    ),
    "EXPORT": (
        "The user asks to download their account information or previous invoices in a portable format "
        "while leaving their profile and account in place."
    ),
    "MARKETING_OPT_OUT": (
        "The user asks to stop promotional/marketing communications only, while explicitly keeping "
        "the account and purchase history active."
    ),
    "SUPPORT": (
        "The user is requesting help with login, account access, or password reset, and explicitly "
        "asks not to close or delete the account."
    ),
    "OTHER": (
        "Any other non-deletion request or inquiry."
    ),
}


def build_request_intent_question() -> Choice:
    """Returns the typed TypeSafe Choice question for request intent classification."""
    return Choice(
        instructions=REQUEST_INTENT_INSTRUCTIONS,
        criteria=REQUEST_INTENT_CRITERIA,
    )
