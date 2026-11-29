"""T2631: every free turn fits a 32K-token window: tool results clipped, requests cut, our own prompt lean."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from todoimpl.runner import piturn

FIT = Path(piturn.__file__).with_name("pi") / "fit.ts"
RUN = """
const f = await import(process.argv[1]);
let raw = "";
for await (const chunk of process.stdin) raw += chunk;
const [fn, args] = JSON.parse(raw);
console.log(JSON.stringify(f[fn](...args)));
"""


def _node() -> str:
    found = piturn.find_pi()
    node = found[0] if found else shutil.which("node")
    if node is None:
        pytest.skip("no node")
    return node


def _call(fn: str, *args: object) -> Any:  # noqa: ANN401 - the JS function's JSON answer
    done = subprocess.run(  # noqa: S603 - node on the repo's own module
        [_node(), "--input-type=module", "-e", RUN, str(FIT)], input=json.dumps([fn, list(args)]),
        capture_output=True, text=True, timeout=30, check=True,
    )  # fmt: skip
    return json.loads(done.stdout)


def _turn(results: int, chars: int) -> list[dict[str, Any]]:
    messages: list[dict[str, Any]] = [{"role": "user", "content": "the task"}]
    for i in range(results):
        call = {"type": "toolCall", "id": f"t{i}", "name": "bash", "arguments": {"command": "cat f"}}
        messages.append({"role": "assistant", "content": [{"type": "text", "text": "y" * 2000}, call]})
        messages.append({"role": "toolResult", "toolCallId": f"t{i}", "content": [{"type": "text", "text": "x" * chars}]})
    return messages


def _size(messages: list[dict[str, Any]]) -> int:
    return sum(len(json.dumps(m, separators=(",", ":"))) for m in messages)


def test_t2631_a_long_turn_is_cut_to_the_32k_budget_keeping_the_task_and_the_tail() -> None:
    room = _call("budget", piturn.WINDOW, piturn.ANSWER, "s" * 5000)
    assert room * 1 // 3 + 1500 + piturn.ANSWER + 5000 // 3 <= piturn.WINDOW + 1  # chars at 3 per token
    messages = _turn(12, 30_000)
    out = _call("fit", messages, room)
    assert _size(messages) > 5 * room
    assert _size(out) <= room
    assert out[0] == messages[0]
    assert len(out) == len(messages)  # no message goes: every tool call keeps its result
    assert out[-1]["content"][0]["text"].startswith("x" * 100)  # the newest result is clipped, not dropped
    assert "32K window" in out[1 + 1]["content"][0]["text"]


def test_t2631_a_turn_inside_the_budget_is_sent_as_it_is() -> None:
    messages = _turn(3, 1000)
    assert _call("fit", messages, 100_000) == messages


def test_t2631_one_tool_result_keeps_its_head_and_tail() -> None:
    text = "HEAD" + "m" * 50_000 + "TAIL"
    out = _call("clip", text)
    assert out.startswith("HEAD")
    assert out.endswith("TAIL")
    assert "grep, head or sed -n" in out
    assert len(out) < 12_500
    assert _call("clip", "short") == "short"


def test_t2631_pi_is_told_the_32k_window_and_compacts_against_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("TODOIMPL_FREE_GATEWAY", raising=False)
    home = piturn.agent_dir(tmp_path)
    model = json.loads((home / "models.json").read_text())["providers"]["omniroute"]["models"][0]
    settings = json.loads((home / "settings.json").read_text())
    assert (model["contextWindow"], model["maxTokens"]) == (32_000, piturn.ANSWER)
    assert settings["compaction"]["reserveTokens"] == piturn.ANSWER
    assert settings["compaction"]["keepRecentTokens"] < piturn.WINDOW - piturn.ANSWER


def test_t2631_the_board_prompt_drops_lines_it_already_said(tmp_path: Path) -> None:
    boiler = "Fix this error / bring this wait under 1 s without breaking existing behaviour."
    prompt = f"### part 0\n{boiler}\nError: a\n\n### part 1\n{boiler}\nError: b\n"
    text, context = piturn.lean(prompt, tmp_path)
    assert text.count(boiler) == 1
    assert "Error: a" in text
    assert "Error: b" in text
    assert text.count("\n\n") == prompt.count("\n\n")  # short lines (blank ones too) stay
    assert context


def test_t2631_big_repo_rules_are_named_not_loaded(tmp_path: Path) -> None:
    (tmp_path / "CLAUDE.md").write_text("r" * 39_000, encoding="utf-8")
    text, context = piturn.lean("do it", tmp_path)
    assert not context
    assert f"{tmp_path / 'CLAUDE.md'} (39000 chars)" in text
    argv = piturn.pi_argv(("node", "cli.js"), tmp_path, None, peer=False, context=context)
    assert "--no-context-files" in argv
    (tmp_path / "CLAUDE.md").write_text("small rules", encoding="utf-8")
    assert piturn.lean("do it", tmp_path) == ("do it", True)
    assert "--no-context-files" not in piturn.pi_argv(("node", "cli.js"), tmp_path, None, peer=False)


def test_t2631_the_extension_wires_both_cuts() -> None:
    board = FIT.with_name("board.ts").read_text(encoding="utf-8")
    assert 'from "./fit.ts"' in board
    assert 'pi.on("context"' in board
    assert 'pi.on("tool_result"' in board
