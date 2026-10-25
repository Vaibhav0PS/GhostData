"""TypeSafe Jev question definitions for request classification."""

from typing import Dict
from typesafe_sdk import Choice, Noul

AUTHORIZATION_INSTRUCTIONS = 'Does the person authorize deleting their account or personal data, or ask to verify or finish a previous deletion?'
AUTHORIZATION_CRITERIA = {
    'true': 'The person requests deletion, removal of remaining personal copies, or an audit/confirmation of a previous deletion. They may also permit required records to remain.',
    'false': 'The person only asks how deletion works, discusses a hypothetical deletion, explicitly refuses deletion, or requests access, export, correction, or marketing opt-out while keeping their account.'
}

def build_authorization_question() -> Noul:
    return Noul(instructions=AUTHORIZATION_INSTRUCTIONS, criteria=AUTHORIZATION_CRITERIA)

REQUEST_INTENT_INSTRUCTIONS: str = (
    "Does this message authorize deletion of the person's account or personal data, "
    "including checking or completing an earlier deletion? If not, which action does it request?"
)

REQUEST_INTENT_CRITERIA: Dict[str, str] = {
    "DELETION": (
        "The user explicitly asks to erase, delete, purge, or permanently remove their account "
        "or personal data, or asks to verify/finish a prior deletion. Deletion remains authorized "
        "when the message also asks to stop marketing or retain permitted security records."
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
        "An informational question about how deletion works, a hypothetical request, an explicit "
        "instruction not to delete, or another message that does not authorize deletion."
    ),
}


def build_request_intent_question() -> Choice:
    """Returns the typed TypeSafe Choice question for request intent classification."""
    return Choice(
        instructions=REQUEST_INTENT_INSTRUCTIONS,
        criteria=REQUEST_INTENT_CRITERIA,
    )
