"""Write test/fixtures/audit_home.json, a small home, and audit_answers.json, what the Python audit says of it.

PYTHONPATH=../../server python3 tool/write_audit_answers.py
"""

from __future__ import annotations

import gzip
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SINCE = datetime(2026, 10, 15, tzinfo=UTC).timestamp()
UNTIL = datetime(2026, 10, 22, tzinfo=UTC).timestamp()
DONE = "aaaaaaaa-1111-4111-8111-000000000001"
LEFT = "bbbbbbbb-2222-4222-8222-000000000002"
OPEN = "cccccccc-3333-4333-8333-000000000003"
DONE_TEXT = (
    "diet guard meal times picker\n\nallow user to pick meal hours in intervals of fifteen minutes "
    "instead of typing them, remember the last chosen catering option"
)
LEFT_TEXT = (
    "spellcode audio from first frame\n\nplay hub music and ambience immediately when the godot game "
    "opens, no silent splash screen, crossfade between rooms"
)
PLAN = "{HOME}/.claude/handoff/plan.md"
WINDOW = ["--since", str(SINCE), "--until", str(UNTIL)]


def _user(stamp: str, content: object, cwd: str = "{HOME}/src/demo") -> dict[str, Any]:
    return {"type": "user", "timestamp": stamp, "cwd": cwd, "message": {"role": "user", "content": content}}


def _say(
    stamp: str,
    mid: str,
    usage: tuple[int, int, int, int],
    *tools: tuple[str, str, dict[str, Any]],
    **more: object,
) -> dict[str, Any]:
    kinds = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
    return {
        "type": "assistant",
        "timestamp": stamp,
        "cwd": "{HOME}/src/demo",
        "message": {
            "id": mid,
            "model": "claude-opus-5-5",
            "usage": dict(zip(kinds, usage, strict=True)),
            "content": [{"type": "tool_use", "id": i, "name": n, "input": v} for i, n, v in tools],
        },
        **more,
    }


def _result(stamp: str, tool: str, text: str) -> dict[str, Any]:
    return _user(stamp, [{"type": "tool_result", "tool_use_id": tool, "content": text}])


def _lines(*records: dict[str, Any]) -> str:
    return "\n".join(json.dumps(one, separators=(",", ":")) for one in records) + "\n"


def _note(note: str, status: str, text: str) -> str:
    made = 'created="2026-09-01T00:00:00.000" updated="2026-10-20T10:00:00.000"'
    return f'<!-- @note id="{note}" priority="high" status="{status}" {made} -->\n{text}\n'


def _status(note: str, status: int, stamp: str) -> dict[str, Any]:
    return {
        "id": note,
        "fields": {"status": [status, f"{stamp}-0000-dev1"]},
        "deleted": False,
        "deleted_hlc": None,
    }


def home() -> dict[str, str]:
    """Each file of the home; a name that ends in .gz holds its plain text."""
    day = "2026-10-20T"
    devices = json.dumps(
        {
            DONE: _status(DONE, 2, f"{day}12:00:00.000Z"),
            LEFT: _status(LEFT, 3, f"{day}13:00:00.000Z"),
        },
    )
    shot = {"file_path": "{HOME}/shot.png"}
    return {
        ".claude/CLAUDE.md": "Say what you do.\n" * 40,
        ".claude/rules/one.md": "A rule.\n" * 30,
        ".claude/skills/draw/SKILL.md": "---\nname: draw\ndescription: Draws a picture\n---\nText\n",
        ".claude.json": json.dumps({"mcpServers": {"mail": {"command": "mail"}}}),
        "src/todo/BACKLOG.md": "<!-- todo-backlog v1 -->\n\n"
        + _note(DONE, "done", DONE_TEXT)
        + _note(LEFT, "abandoned", LEFT_TEXT)
        + _note(OPEN, "todo", "book guard volume buttons"),
        "data/cloud/firebase_backups/kuhy-syncs-2026-10-21.json.gz": json.dumps(
            {"todo-sync": {"notes": {"dev1~2Ejson": devices}}},
        ),
        ".claude/projects/-demo/s1.jsonl": _lines(
            _user(f"{day}09:00:00Z", DONE_TEXT),
            _say(
                f"{day}09:01:00Z",
                "m1",
                (10, 500, 0, 30000),
                ("t1", "Read", shot),
                ("t2", "Bash", {"command": "ls"}),
            ),
            _result(f"{day}09:01:10Z", "t1", "x" * 400),
            _result(f"{day}09:01:11Z", "t2", "{FILL}"),
            _say(f"{day}09:02:00Z", "m2", (5, 900, 30000, 6000), ("t3", "Agent", {"description": "look"})),
            _say(
                f"{day}09:03:00Z",
                "m3",
                (5, 100, 36000, 400),
                ("t4", "Bash", {"command": "git commit -m one; note_claim.sh " + DONE}),
            ),
            _result(f"{day}09:03:10Z", "t4", "done"),
            _say(
                f"{day}09:04:00Z",
                "m4",
                (5, 2000, 190000, 900),
                ("t6", "Write", {"file_path": PLAN, "content": "x"}),
            ),
        ),
        ".claude/projects/-demo/s1/subagents/agent-a1.jsonl": _lines(
            _user(f"{day}09:02:05Z", "look at it"),
            _say(
                f"{day}09:02:10Z",
                "a1",
                (20, 700, 0, 9000),
                ("t5", "Grep", {"pattern": "x"}),
                isSidechain=True,
            ),
            _result(f"{day}09:02:12Z", "t5", "z" * 900),
            _say(f"{day}09:02:20Z", "a2", (20, 300, 9000, 800), isSidechain=True),
        ),
        ".claude/projects/-demo/s3.jsonl": _lines(
            _user(f"{day}10:00:00Z", f"Implement {PLAN}"),
            _say(f"{day}10:01:00Z", "c1", (5, 100, 0, 20000), ("t7", "mcp__mail__read", {})),
        ),
        ".claude/projects/-home/s2.jsonl": _lines(
            _user("2026-10-14T20:00:00Z", LEFT_TEXT, "{HOME}"),
            _say("2026-10-14T20:01:00Z", "b1", (10, 400, 0, 12000)) | {"cwd": "{HOME}"},
            _say("2026-10-16T08:00:00Z", "b2", (10, 600, 12000, 700)) | {"cwd": "{HOME}"},
        ),
        ".claude/token-report/ledger.jsonl": json.dumps(
            {"date": "2026-10-12", "lever": "fewer files", "metric": "usd_per_day", "baseline": 90.0},
        )
        + "\n",
        ".claude/token-report/history/2026-10-14.json": json.dumps(
            {
                "v": 2,
                "generated": "2026-10-14T00:00:00+00:00",
                "window": {"since": SINCE - 7 * 86400, "until": SINCE},
                "metrics": {"usd_per_day": 0.4, "usd_total": 2.8, "standing_tokens_est": 100},
            },
        ),
    }


def build(folder: Path) -> None:
    """Make the home; the files are as old as their place in the list."""
    for index, (name, text) in enumerate(home().items()):
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        data = text.replace("{HOME}", str(folder)).replace("{FILL}", "y" * 8100).encode()
        path.write_bytes(gzip.compress(data) if name.endswith(".gz") else data)
        os.utime(path, (UNTIL - 60 * index, UNTIL - 60 * index))


def main() -> None:
    """Ask the Python audit."""
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name).resolve()
        build(folder)
        env = {"PATH": os.environ["PATH"], "HOME": name, "PYTHONPATH": os.environ["PYTHONPATH"]}
        ask = [sys.executable, "-m"]
        report = subprocess.run(  # noqa: S603
            [*ask, "todoimpl.tokens.audit", *WINDOW, "--recommend"],
            env=env,
            check=True,
            capture_output=True,
            text=True,
        ).stdout
        checkup = subprocess.run(  # noqa: S603
            [*ask, "todoimpl.tokens.audit.checkup"],
            env=env,
            check=True,
            capture_output=True,
            text=True,
        ).stdout
        written = folder / ".claude/token-report"
        case = {
            "window": [SINCE, UNTIL],
            "report": report,
            "checkup": checkup,
            "snapshot": json.loads((written / "weekly.json").read_text()),
            "notes": json.loads((written / "notes.json").read_text())["notes"],
        }
    fixtures = Path(__file__).parent.parent / "test/fixtures"
    for file, data in (("audit_home", home()), ("audit_answers", case)):
        text = re.sub(re.escape(name), "{HOME}", json.dumps(data, indent=1, ensure_ascii=False))
        (fixtures / f"{file}.json").write_text(text + "\n")


if __name__ == "__main__":
    main()
