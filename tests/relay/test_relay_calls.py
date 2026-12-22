"""contracts/relay-calls.json is what the server's kind table answers (the PC page's Dart table reads it too)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import relay_calls  # noqa: E402


def test_the_shared_table_is_current() -> None:
    """A kind added or re-routed on the server fails here until `make relay-calls` rewrites the file."""
    assert (ROOT / "contracts" / "relay-calls.json").read_text(encoding="utf-8") == relay_calls.text()
