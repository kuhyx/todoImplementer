"""An unattended run takes the recommended option of its own reversible asks itself (T2687).

Nobody answers an umbrella child, an error run or a token run: its asks never reach the card as buttons (asks are
read per card), so the 24 h auto-adopt of `AskService.adopt_due` never comes either. Live (4447348f-0,
2026-12-12): the tutor child's only open item was a choice ("Accept typing the E2E passphrase by hand after a
reinstall? | *approve | change | risk=reversible"). Each live check ended `D:` with that ask and C2 open, the
fix turns had nothing to edit, and after three revives the card sat in Needs you, against kuhy's rule that
automatic and umbrella cards are always running or done.

Now, once per run, when such a live check leaves criteria open and its reply holds a choice the fixed risk rule
(`asks/risk.py`) lets stay `reversible`, the board takes its recommended option, as the auto-adopt would. The
answer goes in the run's notes (every later turn reads it), and the run goes back to implement with the report:
it carries the answer out (no edit when the answer keeps things as they are) and the next live check ticks
the criteria it settles. A risky choice is never taken: that run still rests on kuhy as before.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from todoimpl.asks.parse import parse_asks
from todoimpl.errors.marks import unattended

if TYPE_CHECKING:
    from .pipeline import Driver

KEY: Final = "self_decided"
DECIDED: Final = (
    "(runner) Nobody answers this unattended run's asks, so the board took the recommended option of each "
    "reversible choice, as kuhy's 24 h auto-adopt would: {answers}. Treat each as kuhy's answer: carry it "
    "out (no edit when it keeps things as they are), then tick every criterion it settles and name the "
    "decision in that checklist row. Do not ask it again."
)


def answers(reply: str) -> list[tuple[str, str, str]]:
    """Return (id, question, recommended option) of every reversible choice in the reply."""
    return [
        (a.id, a.title, a.recommended)
        for a in parse_asks(reply)
        if a.type == "choice" and a.risk == "reversible" and a.recommended
    ]


def take(d: Driver) -> str | None:
    """Take the reply's reversible choices for an unattended run once; return "implement", else None."""
    extra = d.state.extra
    if not unattended(d.state) or extra.get(KEY):
        return None
    found = answers(str(extra.get("last_reply", "")))
    if not found:
        return None
    text = "; ".join(f"{ident} ({title}): {option}" for ident, title, option in found)
    extra[KEY] = {ident: option for ident, _, option in found}
    extra.setdefault("notes", []).append(DECIDED.format(answers=text))
    d.activity(f"took the recommended answer itself (nobody answers this run): {text}")
    return "implement"
