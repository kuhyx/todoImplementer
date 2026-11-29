"""The parts of a board turn's `claude` argv that `piturn.py` acts on (T2624). Stdlib only."""

from __future__ import annotations

import contextlib
import json
import re
from dataclasses import dataclass, field
from typing import Any

# Claude flags that take a list (values up to the next `--flag`) or one value; the rest are switches.
LISTS = frozenset({"--add-dir", "--allowedTools", "--disallowedTools"})
VALUES = frozenset(
    {
        "-p",
        "--model",
        "--output-format",
        "--permission-mode",
        "--effort",
        "--mcp-config",
        "--setting-sources",
        "--tools",
        "--resume",
        "--settings",
        "--system-prompt",
        "--input-format",
    }
)
BASH_RULE = re.compile(r"^Bash\((.+?)(:\*|\*)?\)$")


@dataclass
class Args:
    """The parts of a board turn's `claude` argv the adapter acts on."""

    prompt: str | None = None
    output: str = "text"
    stdin_json: bool = False
    partial: bool = False
    resume: str | None = None
    deny: list[str] = field(default_factory=list)
    mcp: dict[str, Any] = field(default_factory=dict)
    bash_cap: int = 0


def parse(argv: list[str]) -> Args:
    """Read the claude argv the board built (claude.build / freeworker.run); unknown flags are ignored."""
    out, raw, lists = Args(), dict[str, str](), dict[str, list[str]]()
    i = 0
    while i < len(argv):
        flag = argv[i]
        i += 1
        if flag in LISTS:
            vals: list[str] = []
            while i < len(argv) and not argv[i].startswith("--"):
                vals.append(argv[i])
                i += 1
            lists.setdefault(flag, []).extend(vals)
        elif flag in VALUES:
            if flag == "-p" and (i >= len(argv) or argv[i].startswith("--")):
                continue  # `-p` alone: the prompt comes on stdin (peerpipe.stdin_argv)
            raw[flag] = argv[i] if i < len(argv) else ""
            i += 1
        elif flag == "--include-partial-messages":
            out.partial = True
    out.prompt = raw.get("-p")
    out.output = raw.get("--output-format", "text")
    out.stdin_json = raw.get("--input-format") == "stream-json"
    out.resume = raw.get("--resume")
    out.deny = lists.get("--disallowedTools", [])
    with contextlib.suppress(ValueError, TypeError):
        out.mcp = dict(json.loads(raw.get("--mcp-config") or "{}").get("mcpServers", {}))
    with contextlib.suppress(ValueError, TypeError, AttributeError):
        env = json.loads(raw.get("--settings") or "{}").get("env", {})
        out.bash_cap = int(env.get("BASH_MAX_TIMEOUT_MS", 0)) // 1000
    return out


def bash_rules(deny: list[str]) -> list[dict[str, Any]]:
    """Turn `Bash(<prefix>:*)` / `Bash(<prefix>*)` deny rules into the extension's prefix rules."""
    rules = []
    for rule in deny:
        if (hit := BASH_RULE.match(rule)) is not None:
            prefix, star = hit.group(1), hit.group(2)
            rules.append({"p": prefix.rstrip() if star == ":*" else prefix, "w": star == ":*"})
    return rules
