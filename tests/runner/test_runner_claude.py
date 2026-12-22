import subprocess
from pathlib import Path

import pytest
from runnerfakes import Env, executable
from todoimpl.runner import claude, policy


def test_build_has_the_agreed_argv_and_env(world: Env, tmp_path: Path) -> None:
    inv = claude.build("implement", "override\ngo", tmp_path, resume="s1")
    assert inv.argv == (
        str(world.bin / "claude"),
        "-p",
        "override\ngo",
        "--model",
        "claude-sonnet-5-6",  # the role's `sonnet`, as the newest Sonnet id (modelfeed.cli)
        "--output-format",
        "stream-json",
        "--verbose",
        "--include-partial-messages",
        "--permission-mode",
        "acceptEdits",
        "--add-dir",
        str(tmp_path),
        str(policy.shrink_dir()),
        "--effort",
        "high",
        "--strict-mcp-config",
        "--mcp-config",
        '{"mcpServers": {}}',
        "--setting-sources",
        "project",
        "--disable-slash-commands",
        "--tools",
        "default",
        "--resume",
        "s1",
        "--settings",
        policy.turn_settings(hooks_off=False),
        "--system-prompt",
        "",
        "--disallowedTools",
        "Bash(git push:*)",
        "Bash(git push *)",
        *policy.src_deny(),
        "ScheduleWakeup",  # no timer resumes a board turn
    )
    assert inv.env["CLAUDE_AUTO_CONTINUE"] == "0"
    assert inv.env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] == "1"  # no memory section, no git status snapshot
    assert inv.env["CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS"] == "1"
    assert inv.env["CLAUDE_CODE_DISABLE_CLAUDE_MDS"] == "1"  # no CLAUDE.md in the first call
    assert inv.env["CLAUDE_CODE_ATTRIBUTION_HEADER"] == "0"  # no billing line in the system prompt
    assert inv.env["CLAUDE_CODE_PROMPT_CACHE_TTL"] == "5m"  # token round 2026-12-11: no 1h cache writes
    assert inv.env["CLAUDE_CODE_SUBAGENT_PROMPT_CACHE_TTL"] == "5m"
    assert inv.cwd == tmp_path


def test_classify_is_read_only_and_models_follow_roles(
    world: Env, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inv = claude.build("classify", "p", tmp_path, extra_dirs=(tmp_path / "shots",))
    assert inv.argv[12:14] == (str(tmp_path), str(tmp_path / "shots"))
    assert "--resume" not in inv.argv
    assert inv.argv[-10:-5] == ("Bash(git push:*)", "Bash(git push *)", "Edit", "Write", "NotebookEdit")
    assert [claude.model_for(r) for r in ("spec", "plan", "implement", "classify")] == [
        "sonnet",
        "sonnet",
        "sonnet",
        "haiku",
    ]
    assert claude.model_for("manager") == "sonnet"
    monkeypatch.setenv("TODOIMPL_MODEL", "haiku")
    assert claude.model_for("implement") == "haiku"


def test_claude_bin_prefers_env_then_path_then_local_bin(world: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TODOIMPL_CLAUDE", "/opt/claude")
    assert claude.claude_bin() == "/opt/claude"
    monkeypatch.delenv("TODOIMPL_CLAUDE")
    assert claude.claude_bin() == str(world.bin / "claude")
    monkeypatch.setenv("PATH", "/nonexistent")
    assert claude.claude_bin() == str(world.home / ".local" / "bin" / "claude")


def test_kill_tree_escalates_to_sigkill_and_tolerates_dead_groups(tmp_path: Path) -> None:
    stubborn = tmp_path / "stubborn.sh"
    executable(stubborn, "#!/bin/bash\ntrap '' TERM\necho ready\nsleep 20\n")
    proc = subprocess.Popen([str(stubborn)], stdout=subprocess.PIPE, text=True, start_new_session=True)
    assert proc.stdout is not None
    assert proc.stdout.readline() == "ready\n"
    claude.kill_tree(proc, grace=0.2)
    assert proc.returncode == -9
    proc.stdout.close()
    done = subprocess.Popen(["true"], start_new_session=True)
    done.wait()
    claude.kill_tree(done, grace=0.1)


def test_t1833_every_turn_of_a_card_holds_the_same_phone_slot_owner(world: Env, tmp_path: Path) -> None:
    worktree = tmp_path / "abcd1234-0" / "wt"
    first = claude.build("implement", "go", worktree)
    again = claude.build("implement", "go", worktree, resume="s1")
    assert first.env["PHONE_LEASE_OWNER"] == again.env["PHONE_LEASE_OWNER"] == "todoimpl:abcd1234-0"


def test_effort_comes_from_the_caller_else_the_roles_default(tmp_path: Path) -> None:
    def effort(inv: claude.Invocation) -> str | None:
        return inv.argv[inv.argv.index("--effort") + 1] if "--effort" in inv.argv else None

    assert effort(claude.build("manager", "p", tmp_path)) == "high"
    assert effort(claude.build("implement", "p", tmp_path, effort="high")) == "high"
    assert effort(claude.build("manager", "p", tmp_path, effort="low")) == "low"
    assert effort(claude.build("implement", "p", tmp_path)) == "high"
    assert effort(claude.build("classify", "p", tmp_path)) == "low"


def test_an_existing_todo_images_root_is_readable_by_every_turn(
    world: Env, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "todo-images"
    monkeypatch.setenv("TODOIMPL_IMAGES_ROOT", str(root))
    assert str(root) not in claude.build("implement", "p", tmp_path / "wt").argv
    root.mkdir()
    argv = claude.build("implement", "p", tmp_path / "wt").argv
    assert argv[argv.index("--add-dir") + 1 : argv.index("--add-dir") + 3] == (
        str(tmp_path / "wt"),
        str(root),
    )
