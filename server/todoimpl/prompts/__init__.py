"""Stage prompts for the Claude sessions the runner starts."""

from __future__ import annotations

from .context import PromptContext
from .kind import Kind, detect_kind
from .proof import live_proof
from .texts import STAGES

STAGES["live_proof"] = live_proof  # here, not in texts.py: proof.py builds on texts

__all__ = ["STAGES", "Kind", "PromptContext", "detect_kind"]
