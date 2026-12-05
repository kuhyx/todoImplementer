"""pi's RPC events as Claude Code's `stream-json` lines, for `piturn.py` (T2624). Stdlib only.

Out: `system`/`init`, `assistant` (`tool_use`, usage), `user` (`tool_result`), `stream_event`, `result`.
In: stdin `user` lines; each after the prompt is steered in and replayed with its `uuid` (`peerpipe.py`).
"""

from __future__ import annotations

import contextlib
import json
import subprocess
import sys
import threading
from pathlib import Path
from typing import IO, Any

from todoimpl.runner.piargs import Args

MODEL = "free-best"
TOOLS = ("read", "bash", "edit", "write")
NAMES = {"bash": "Bash", "read": "Read", "edit": "Edit", "write": "Write", "run_job": "mcp__peer__run_job"}
USAGE = {  # Claude's usage key: pi's
    "input_tokens": "input",
    "output_tokens": "output",
    "cache_read_input_tokens": "cacheRead",
    "cache_creation_input_tokens": "cacheWrite",
}


# pi's delta event -> (Claude's delta type, the field its text sits in). A reasoning model writes thinking and
# tool-call deltas for a minute before its first text, and those are as much its output as text (stall-model).
DELTAS = {
    "text_delta": ("text_delta", "text"),
    "thinking_delta": ("thinking_delta", "thinking"),
    "toolcall_delta": ("input_json_delta", "partial_json"),
}


def partial_block(delta: dict[str, Any]) -> dict[str, Any] | None:
    """Return Claude's `content_block_delta` for a pi delta (text, thinking or tool-call arguments), else None."""
    mapped = DELTAS.get(str(delta.get("type")))
    if mapped is None:
        return None
    kind, field = mapped
    return {
        "type": "content_block_delta",
        "index": delta.get("contentIndex", 0),
        "delta": {"type": kind, field: delta.get("delta", "")},
    }


def tool_input(name: str, args: object) -> dict[str, Any]:
    """Return a pi tool call's arguments as the Claude tool's input (`path` is `file_path` there)."""
    got = dict(args) if isinstance(args, dict) else {}
    if name in {"read", "edit", "write"} and "path" in got:
        got["file_path"] = got.pop("path")
    return got


def text_of(content: object) -> str:
    """Join the text blocks of a pi message's content (a string is its own text)."""
    if isinstance(content, str):
        return content
    blocks = content if isinstance(content, list) else []
    return "".join(str(b.get("text", "")) for b in blocks if isinstance(b, dict) and b.get("type") == "text")


def usage(raw: object) -> dict[str, int]:
    """Pi's usage as Claude's (`ctxcap.USAGE` reads the input side)."""
    got = raw if isinstance(raw, dict) else {}
    return {k: int(got.get(v) or 0) for k, v in USAGE.items()}


class Turn:
    """One pi process and the Claude stream it is turned into."""

    def __init__(self, args: Args, out: IO[str], cwd: Path) -> None:  # noqa: D107
        self.args, self.out, self.cwd = args, out, cwd
        self.sid = ""
        self.calls = 0
        self.lock = threading.Lock()
        self.steered: dict[str, list[str]] = {}  # text -> uuids sent, in order, not yet taken by pi
        self.users = 0
        self.last: dict[str, Any] | None = None  # the last assistant message
        self.texts: list[str] = []
        self.done = threading.Event()
        self.result: dict[str, Any] | None = None
        self.proc: subprocess.Popen[str] | None = None

    def emit(self, obj: dict[str, Any]) -> None:
        """Write one Claude stream line (stream-json only)."""
        if self.args.output != "stream-json":
            return
        with self.lock:
            self.out.write(json.dumps({**obj, "session_id": self.sid}, ensure_ascii=False) + "\n")
            self.out.flush()

    def send(self, obj: dict[str, Any]) -> None:
        """Write one RPC command to pi."""
        proc = self.proc
        if proc is None or proc.stdin is None:
            return
        with contextlib.suppress(OSError, ValueError):
            proc.stdin.write(json.dumps(obj, ensure_ascii=False) + "\n")
            proc.stdin.flush()

    def steer(self, text: str, uid: str | None) -> None:
        """Hand a peer message to the running turn; its replay (with `uid`) waits until pi takes it."""
        if uid:
            self.steered.setdefault(text, []).append(uid)
        self.send({"type": "prompt", "message": text, "streamingBehavior": "steer"})

    def on_event(self, ev: dict[str, Any]) -> None:
        """Turn one pi RPC line into what Claude would have written."""
        kind = ev.get("type")
        if kind == "response" and ev.get("command") == "get_state":
            data = ev.get("data") or {}
            self.sid = str(data.get("sessionId") or "")
            self.emit(
                {
                    "type": "system",
                    "subtype": "init",
                    "model": MODEL,
                    "cwd": str(self.cwd),
                    "tools": [NAMES.get(t, t) for t in TOOLS],
                    "harness": "pi",
                }
            )
        elif kind == "response" and ev.get("success") is False:
            self.fail(f"pi refused {ev.get('command')}: {ev.get('error')}")
        elif kind == "message_update" and self.args.partial:
            block = partial_block(ev.get("assistantMessageEvent") or {})
            if block is not None:
                self.emit({"type": "stream_event", "event": block, "parent_tool_use_id": None})
        elif kind == "message_start" and (ev.get("message") or {}).get("role") == "user":
            self.users += 1
            text = text_of(ev["message"].get("content"))
            if self.users > 1 and (uids := self.steered.get(text)):
                msg = {"role": "user", "content": text}
                self.emit(
                    {
                        "type": "user",
                        "uuid": uids.pop(0),
                        "message": msg,
                        "isReplay": True,
                        "parent_tool_use_id": None,
                    }
                )
        elif kind == "message_end":
            self.message(ev.get("message") or {})
        elif kind == "agent_end":
            self.finish()

    def message(self, msg: dict[str, Any]) -> None:
        """Write a finished assistant message or tool result as Claude's `assistant` / `user` line."""
        role = msg.get("role")
        if role == "assistant":
            self.calls += 1
            self.last = msg
            blocks: list[dict[str, Any]] = []
            for b in msg.get("content") or []:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "text" and b.get("text"):
                    blocks.append({"type": "text", "text": b["text"]})
                    self.texts.append(str(b["text"]))
                elif b.get("type") == "thinking":
                    blocks.append({"type": "thinking", "thinking": b.get("thinking", "")})
                elif b.get("type") == "toolCall":
                    name = str(b.get("name"))
                    blocks.append(
                        {
                            "type": "tool_use",
                            "id": b.get("id"),
                            "name": NAMES.get(name, name),
                            "input": tool_input(name, b.get("arguments")),
                        }
                    )
            body = {
                "id": f"pi-{self.sid[:8]}-{self.calls}",
                "type": "message",
                "role": "assistant",
                "model": MODEL,
                "content": blocks,
                "usage": usage(msg.get("usage")),
                "stop_reason": msg.get("stopReason"),
            }
            self.emit({"type": "assistant", "message": body, "parent_tool_use_id": None})
        elif role == "toolResult":
            block = {
                "type": "tool_result",
                "tool_use_id": msg.get("toolCallId"),
                "content": text_of(msg.get("content")),
                "is_error": msg.get("isError") is True,
            }
            self.emit(
                {"type": "user", "message": {"role": "user", "content": [block]}, "parent_tool_use_id": None}
            )

    def finish(self) -> None:
        """Write the turn's `result`: the last assistant message's text, an error if pi stopped on one."""
        last = self.last or {}
        error = last.get("stopReason") in {"error", "aborted"} or not self.last
        text = text_of(last.get("content")) or (self.texts[-1] if self.texts else "")
        if error:
            why = str(last.get("errorMessage") or last.get("stopReason") or "pi ended without an answer")
            self.end(is_error=True, text=f"free model error: {why}")
        else:
            self.end(is_error=False, text=text)

    def fail(self, why: str) -> None:
        """End the turn as an error before pi produced an answer."""
        self.end(is_error=True, text=why)

    def end(self, *, is_error: bool, text: str) -> None:
        """Write the one `result` line (later calls do nothing) and let the main thread stop pi."""
        if self.done.is_set():
            return
        u = usage((self.last or {}).get("usage"))
        res: dict[str, Any] = {
            "type": "result",
            "subtype": "error_during_execution" if is_error else "success",
            "is_error": is_error,
            "result": text,
            "num_turns": self.calls,
            "total_cost_usd": 0.0,
            "usage": u,
            "modelUsage": {
                MODEL: {"inputTokens": u["input_tokens"], "outputTokens": u["output_tokens"], "costUSD": 0.0}
            },
            "permission_denials": [],
        }
        if is_error:
            res["errors"] = [text]
        self.result = res
        self.emit(res)
        self.done.set()


def read_stdin(turn: Turn, first: threading.Event, box: list[str]) -> None:
    """Take Claude `user` lines from stdin: the first is the prompt, later ones are peer messages."""
    for line in sys.stdin:
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if not isinstance(obj, dict) or obj.get("type") != "user":
            continue
        text = text_of((obj.get("message") or {}).get("content"))
        if not first.is_set():
            box.append(text)
            first.set()
        else:
            turn.steer(text, obj.get("uuid"))
    first.set()  # EOF before any prompt: run nothing


def pump(turn: Turn, stream: IO[str]) -> None:
    """Feed pi's stdout lines to the turn until pi exits."""
    for line in stream:
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if isinstance(ev, dict):
            turn.on_event(ev)
    turn.done.set()  # pi exited: main writes the error result if none was written
