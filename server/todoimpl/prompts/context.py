"""Everything a stage prompt may mention, as one frozen value the runner fills per call."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class PromptContext:
    """Inputs for `build`. Optional fields default to empty so early stages stay short."""

    title: str
    body: str
    repo: str
    worktree: Path
    run_dir: Path
    done_check: str | None = None
    plan_md: str = ""
    spec_answers: tuple[tuple[str, str], ...] = ()  # (question title, kuhy's answer)
    notes: tuple[str, ...] = ()  # kuhy's "Send to Claude" messages, oldest first
    failure_tail: str = ""  # tail of the failed live_check / checks output
    handoff: str = ""  # summary carried into a fresh session after idle
    phone: dict[str, Any] | None = None  # phone_ready.json of a run whose phone is attached now
    pixel: bool = False  # a live check with the Pixel in adb: it tests on the phone first (T2685)
    brief: str = ""  # umbrella manager: this round's children, rendered by the runner
    base: str = "main"  # the repo's default branch on origin: where a session lands its work
    resumed: bool = False  # the session is resumed: it already holds plan.md, so prompts name its path only
    tier: str = ""  # cheap-tier addendum for implement-role prompts (prompts/tier.py); "" = normal tier
    parts: str = ""  # a repo task's parts and the tick command (repotask/prompt.py); "" for a section
