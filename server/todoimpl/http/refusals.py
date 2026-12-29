"""The words of a refused click: which action, and what the card does instead (C11, C20, C21)."""

from __future__ import annotations

PROMPT_ACTIONS = frozenset({"allow", "deny"})  # the buttons of a prompt in the card's terminal
STATE_WORDS = {  # what kuhy reads on the card (web STATUS_LABEL), as "the card ..."
    "backlog": "is in Backlog",
    "yours": "is Yours",
    "cancelled": "is abandoned",
    "queued": "is queued",
    "working": "is working",
    "paused_limit": "is paused on the plan limit",
    "shipping": "is shipping",
    "waiting_phone_update": "is waiting for the phone",
    "needs_you": "needs you",
    "finished": "is finished",
    "done": "is done",
    "done_manually": "is done manually",
}


def not_offered(action: str, status: str, *, listed: bool = False) -> str:
    """Return why a card refuses an action it does not list (or lists disabled with no reason)."""
    state = STATE_WORDS.get(status, f"is {status}")
    if action in PROMPT_ACTIONS:  # the prompt he saw went before his tap came (21b9c44a-0, 2026-12-29)
        return f"nothing left to {action}: that prompt is gone, the card {state}"
    return f"{action} {'is disabled' if listed else "isn't offered"}: the card {state}"
