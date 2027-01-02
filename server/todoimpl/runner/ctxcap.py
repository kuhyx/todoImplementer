"""Context cap: a board session never grows past `ctx_cap_tokens` tokens or `call_cap` calls (DOCS-turns.md).

The stream of both routes (plan CLI and credit SDK) carries each assistant message's usage. Its main-thread
context is input + cache creation + cache read tokens; a subagent's message (`parent_tool_use_id` set) is
another context and is ignored. A call is one main-thread assistant message (`Meter`). At or above either cap
the turn is stopped once no tool call is in flight (after the current tool result, never mid-call) and the
role's next turn starts a fresh session seeded from the server-built handoff summary. A cap stop is neither a
crash nor a kill: it touches no retry counter, adds no backoff and never rests the card on kuhy.
"""

from __future__ import annotations

from typing import Any

USAGE = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")


def context_of(event: dict[str, Any]) -> int | None:
    """Return the main-thread context of an assistant event, None for any other event or a subagent's."""
    message = event.get("message")
    if event.get("parent_tool_use_id") is not None or not isinstance(message, dict):
        return None
    usage = message.get("usage")
    if not isinstance(usage, dict):
        return None
    total = sum(v for k in USAGE if isinstance(v := usage.get(k), int) and not isinstance(v, bool))
    return total or None  # a synthetic message reports no usage: it says nothing about the context


class Meter:
    """Counts a stream's main-thread calls (one per assistant message id) and the tool calls in flight."""

    def __init__(self) -> None:  # noqa: D107
        self.calls = 0
        self.pending: set[str] = set()
        self._seen: set[object] = set()

    def assistant(self, event: dict[str, Any]) -> int | None:
        """Take a main-thread assistant event; return its context (None: not metered)."""
        tokens = context_of(event)
        if tokens is None:
            return None
        message = event["message"]
        mid = message.get("id")
        if mid is None or mid not in self._seen:  # one message streams as several events (thinking, tool_use)
            self._seen.add(mid)
            self.calls += 1
        content = message.get("content")
        for block in content if isinstance(content, list) else []:
            if isinstance(block, dict) and block.get("type") == "tool_use":
                self.pending.add(str(block.get("id")))
        return tokens

    def answered(self, event: dict[str, Any]) -> bool:
        """Take a user event; True when it answered main-thread tool calls and none is in flight any more."""
        message = event.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if event.get("parent_tool_use_id") is not None or not isinstance(content, list):
            return False
        blocks = (b for b in content if isinstance(b, dict) and b.get("type") == "tool_result")
        ids = {str(b.get("tool_use_id")) for b in blocks}
        self.pending -= ids
        return bool(ids) and not self.pending
