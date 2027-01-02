"""Compare `run_hook ti_status` with the Python hook: `compare_status.py PROGRAM [RUNS]`.

Each run gives both the same events, drawn by chance, and compares `term.json` after every one (times masked).
"""

from __future__ import annotations

import json
import os
import random
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HOOK = Path(__file__).parents[3] / "server/todoimpl/term/hooks/ti_status.py"
TIME = re.compile(r"\b1\d{9}\.\d+|\b1\d{9}\b")
KINDS = ("SessionStart", "UserPromptSubmit", "Stop", "Notification", "SessionEnd", "Other")
PROMPTS = (
    "yes we are done",
    " Yes, we're done!\n",
    "yes we are done, but",
    "ĄŁ 🙂 yes we are done",
    "go on",
    None,
    5,
)
TASKS = (None, [], [{"type": "shell"}, {"id": 1}, 3, {"type": None}], [{"type": "subagent"}], "x")


def event(rng: random.Random, folder: str) -> str:
    """Return one event as the JSON Claude would send, sometimes an odd one."""
    sid = rng.choice(["a", "b", "c", "", None])
    data: dict[str, object] = {"hook_event_name": rng.choice(KINDS), "session_id": sid}
    if rng.random() < 0.8:
        data["transcript_path"] = f"{folder}/{sid}.jsonl"
    for key, choices in (
        ("source", ("startup", "clear")), ("cwd", ("/ó x", None)), ("prompt", PROMPTS),
        ("last_assistant_message", ("", None, "🙂ż" * 3000, "done \u2028 \x7f \ud83d", 7, ["x"])),
        ("background_tasks", TASKS), ("session_crons", (None, [], [1, 2])), ("reason", ("other", None)),
        ("notification_type", ("idle_prompt", None)), ("message", ("🙂" * 600, None, "m")),
    ):  # fmt: skip
        if rng.random() < 0.8:
            data[key] = rng.choice(choices)
    return rng.choice(["[]", "x", ""]) if rng.random() < 0.02 else json.dumps(data)


def main() -> int:
    """Print the first event whose result differs, or how many were the same."""
    program, runs = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 20  # noqa: PLR2004
    base = {k: v for k, v in os.environ.items() if k not in {"TMUX", "TODOIMPL_BUILD_CARD"}}
    asked = 0
    for seed in range(runs):
        rng = random.Random(seed)  # noqa: S311 - the same choice each time
        with tempfile.TemporaryDirectory() as folder:
            sides = [Path(folder, "it's py"), Path(folder, "it's da")]
            for side in sides:
                side.mkdir()
                old = {"session_id": "b", "transcript": f"{folder}/b.jsonl", "started_at": 5}
                (side / "term.json").write_text(
                    rng.choice(["x", "[1]", json.dumps(old)]) if side == sides[0] else ""
                )
                (side / "term-env.sh").touch()
            (sides[1] / "term.json").write_bytes((sides[0] / "term.json").read_bytes())
            for _ in range(15):
                Path(folder, f"{rng.choice('abc')}.jsonl").touch()
                sent, seen = event(rng, folder), []
                for side, argv in zip(
                    sides, ([sys.executable, str(HOOK)], [program, "ti_status"]), strict=True
                ):
                    env = base | {"TODOIMPL_RUN_DIR": str(side), "CLAUDE_ENV_FILE": str(side / "env")}
                    done = subprocess.run(argv, input=sent.encode(), env=env, capture_output=True, check=True)  # noqa: S603
                    made = (side / "env").read_text() if (side / "env").exists() else ""
                    files = sorted(one.name for one in side.iterdir())
                    text = TIME.sub("TIME", (side / "term.json").read_text())
                    seen.append((done.stdout, made.replace(f"{side.name[-2:]}/", "/"), files, text))
                asked += 1
                if seen[0] != seen[1]:
                    print(sent[:400], *(str(one)[:900] for one in seen), sep="\n")
                    return 1
    print(f"{asked} events, the same answer")
    return 0


if __name__ == "__main__":
    sys.exit(main())
