"""Coaching a failing free worker (DOCS-umbrella-free.md, "Coaching") and the textgate rules for its tasks.

The free worker has no skill context: a textgate child's task file starts with `TEXTGATE_RULES`, so "it is a
proper noun, keep it" is not available as an excuse unless the rules allow it.
"""

from __future__ import annotations

MAX_COACHED = 3
PROMPT_PHASE = "prompt"

COACHING = (
    "A free worker that fails, declines, misreads the task or leaves a bad diff is coached, not replaced: "
    "DIAGNOSE why first (read its log and `git diff`), fix the CAUSE, then run the freeworker command "
    "again. "
    "Fixes: rewrite or clarify the worker prompt; add the missing context (the scan output, the exact "
    "files and lines to change, a worked example); or split the task "
    f"smaller. Up to {MAX_COACHED} coached attempts per child. Log each one as an issue line with "
    f'phase "{PROMPT_PHASE}" (symptom = what the worker got wrong, action = what you changed in the '
    f"prompt or context). Only after {MAX_COACHED} failed attempts may you finish the work yourself "
    "(`fixed`) or "
    "`escalate`; never do the edits yourself before coaching."
)
