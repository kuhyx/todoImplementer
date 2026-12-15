"""kuhy's magic words: "yes we are done" typed into a session closes it (kuhy, 2026-12-15).

kuhy: "when session CLAIMS it is done/finished user should check it out, see last couple of prompts and
responses and either say a magic word 'yes we are done' or click on 'Done' in gui and actually move the
session to done". A session's claim alone (it stopped with nothing for him) leaves it in Needs you.

The stdlib-only status hook (`hooks/ti_status.py`) keeps its own copy of PHRASE and KEY; a test holds them equal.
"""

from __future__ import annotations

import re

PHRASE = re.compile(r"^\W*yes\W+we(?:'re|\W+are)\W+done\W*$", re.IGNORECASE)
KEY = "done_word_at"  # term.json: when kuhy typed the words into a board card's session


def said(text: object) -> bool:
    """Say whether a prompt is the magic words and nothing else ("Yes, we're done!" counts)."""
    return isinstance(text, str) and PHRASE.match(text.strip()) is not None
