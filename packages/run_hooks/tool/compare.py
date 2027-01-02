"""Compare the built `run_hook` with the Python hooks, on the Bash calls of real transcripts.

`compare.py PROGRAM TRANSCRIPTS`: every call that Python refuses (at most 300) and 300 others, byte for byte.
"""

from __future__ import annotations

import json
import random
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[3] / "server/todoimpl/runner/hooks"))
import bash_bg
import cache_guard

MOST = 300
# Refusals that no real transcript may hold.
RARE = (
    "rm -rf ~/.pub-cache",
    'rm -rf "${HOME}/.npm/_cacache"',
    "true; rm -f /home/kuhy/.m2/repository/x.jar",
    "fvm dart pub cache clean",
    'cd x && git config user.email "t@example.com"',
    "git -C wt config --local user.name A",
)
HOOKS = {"bash_bg": bash_bg.verdict, "cache_guard": cache_guard.verdict}


def calls(folder: Path) -> dict[str, dict[str, object]]:
    """Return the different inputs of Bash under a folder, by their JSON."""
    found: dict[str, dict[str, object]] = {}
    for path in folder.rglob("*.jsonl"):
        for line in path.open(encoding="utf-8", errors="replace"):
            if '"Bash"' not in line:
                continue
            content = (json.loads(line).get("message") or {}).get("content")
            for part in content if isinstance(content, list) else []:
                if isinstance(part, dict) and part.get("name") == "Bash":
                    found[json.dumps(part["input"])] = part["input"]
    return found


def python(name: str, data: dict[str, object]) -> str:
    """Return what the Python hook prints."""
    said = HOOKS[name](data)
    return "" if said is None else json.dumps(said)


def main() -> int:
    """Print how many calls were asked and the ones with another answer."""
    program, folder = sys.argv[1], Path(sys.argv[2])
    found = [*calls(folder).values(), *({"command": one} for one in RARE)]
    random.Random(1).shuffle(found)  # noqa: S311 - a fixed choice
    wrong = 0
    for name in HOOKS:
        refused = [one for one in found if python(name, {"tool_input": one})][:MOST]
        free = [one for one in found if not python(name, {"tool_input": one})][:MOST]

        def same(one: dict[str, object], name: str = name) -> bool:
            data = {"tool_name": "Bash", "tool_input": one}
            done = subprocess.run(  # noqa: S603 - the program of the caller
                [program, name], input=json.dumps(data).encode(), capture_output=True, check=True
            )
            return done.stdout.decode() == python(name, data)

        with ThreadPoolExecutor(8) as pool:
            asked = refused + free
            for one, good in zip(asked, pool.map(same, asked), strict=True):
                if not good:
                    wrong += 1
                    print(name, json.dumps(one)[:300])
        print(f"{name}: {len(refused)} refused, {len(free)} free, of {len(found)} calls; {wrong} differ")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
