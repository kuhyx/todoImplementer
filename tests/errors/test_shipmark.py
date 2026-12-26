"""Closed tickets mark their errors shipped with no Ship (a4dee20 dropped `appfix.shipped`, its only caller)."""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

import pytest
from todoimpl.errors import ledger, settle, shipmark

if TYPE_CHECKING:
    from pathlib import Path


def _ticket(root: Path, key: str, repo: str) -> None:
    ledger.put(root, key, state="ticket", repo=repo, title=key, count=1, starts=0, missing=0)


def _text(*keys: str) -> str:
    return "Fix it\n" + "".join(f"Error-Signature: {key}\n" for key in keys)


def test_keys_move_to_shipped_at_their_repos_head(tmp_path: Path) -> None:
    _ticket(tmp_path, "kartka:abc", "kuhyx/kartka")
    _ticket(tmp_path, "kartka:def", "kuhyx/kartka")
    _ticket(tmp_path, "utils:ghi", "kuhyx/utils")
    ledger.put(tmp_path, "utils:old", state="fixed", repo="kuhyx/utils")
    asked: list[str] = []

    def head(repo: str) -> str:
        asked.append(repo)
        return {"kuhyx/kartka": "a" * 40, "kuhyx/utils": "b" * 40}[repo]

    texts = [_text("kartka:abc", "kartka:def"), _text("utils:ghi", "utils:old", "nobody:x")]
    out = shipmark.mark(tmp_path, texts, 5.0, head)
    data = ledger.load(tmp_path)
    assert asked == ["kuhyx/kartka", "kuhyx/utils"]  # one head per repo
    assert {
        k: (data[k]["state"], data[k].get("commit")) for k in ("kartka:abc", "kartka:def", "utils:ghi")
    } == {
        "kartka:abc": ("shipped", "a" * 40),
        "kartka:def": ("shipped", "a" * 40),
        "utils:ghi": ("shipped", "b" * 40),
    }
    assert data["kartka:abc"]["shipped_at"] == 5.0
    assert (data["utils:old"]["state"], out["utils:old"], out["nobody:x"]) == (
        "fixed",
        "already fixed",
        "no ledger entry",
    )


def test_with_no_commit_only_rechecked_keys_ship(tmp_path: Path) -> None:
    keys = ["a:nolimit-gate", "a:slow-nolimit-gate", "a:heavy-flutter", "a:12ab-stray", "a:971debc861"]
    for key in keys:
        _ticket(tmp_path, key, "kuhyx/a")
    out = shipmark.mark(tmp_path, [_text(*keys)], 1.0, lambda _repo: "")
    states = {k: v["state"] for k, v in ledger.load(tmp_path).items()}
    assert states == {**dict.fromkeys(keys[:4], "shipped"), "a:971debc861": "ticket"}
    assert out["a:971debc861"].startswith("kept a ticket")


def test_settle_then_fixes_what_was_marked(tmp_path: Path) -> None:
    _ticket(tmp_path, "kartka:abc", "kuhyx/kartka")
    shipmark.mark(tmp_path, [_text("kartka:abc")], 7.0, lambda _repo: "c" * 40)
    settle.settle(tmp_path, {})  # no source owns it: fixed at once, build unknown
    entry = ledger.load(tmp_path)["kartka:abc"]
    assert (entry["state"], entry["fixed_build"], entry["installed_at"]) == ("fixed", 0, 7.0)


def _git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True)
    return done.stdout.strip()


@pytest.mark.parametrize("branch", ["main", "master"])  # Sepci0/cleanup-plate has no main
def test_origin_head_fetches_the_pushed_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, branch: str
) -> None:
    src, bare, other = tmp_path / "src", tmp_path / "demo.git", tmp_path / "other"
    _git(tmp_path, "init", "-q", "--bare", "-b", branch, str(bare))
    src.mkdir()
    _git(src, "clone", "-q", str(bare), "demo")
    _git(
        src / "demo", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "a"
    )
    _git(src / "demo", "push", "-q", "origin", f"HEAD:{branch}")
    _git(tmp_path, "clone", "-q", str(bare), str(other))
    _git(other, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "fix")
    _git(other, "push", "-q", "origin", f"HEAD:{branch}")  # pushed from elsewhere: only a fetch sees it
    monkeypatch.setenv("TODOIMPL_SRC", str(src))
    assert shipmark.origin_head("kuhyx/demo") == _git(other, "rev-parse", "HEAD")
    assert shipmark.origin_head("kuhyx/not-cloned-here") == ""
