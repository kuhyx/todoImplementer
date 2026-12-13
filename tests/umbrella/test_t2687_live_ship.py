"""An automatic child whose live revives are spent ships its work instead of asking kuhy (T2687, 3443110d-0).

Live, 2026-12-13: two kartka perf tickets (details.chapters, reader.page) spent both live revives on Sonnet
with real commits, and the automatic card read "2 of 48 children need you". The ticket says "Never hand it to
kuhy"; its work now goes to Checks and Ship, and the errors loop files it again when the error comes back.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from todoimpl.board import state as store
from todoimpl.runner import live
from todoimpl.umbrella import revive, scope

NOW = 1_800_000_000.0
TICKET = "Fix kartka: perf.slow slow wait: details.chapters [76a48d82]\nError-Signature: kartka:76a48d824c"
REPORT = "- [ ] C1: tile 8 list full at 1.84 s after the tap, over the 1 s limit"


def _git(wt: Path, *args: str) -> str:
    out = subprocess.run(["git", "-C", str(wt), *args], check=True, capture_output=True, text=True)
    return out.stdout.strip()


def _child(tmp_path: Path, *, body: str = TICKET, work: bool = True) -> store.RunState:
    wt = tmp_path / "wt"
    wt.mkdir(parents=True)
    _git(wt, "init", "-q")
    (wt / "a.txt").write_text("a\n")
    _git(wt, "add", "-A")
    _git(wt, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "base")
    base = _git(wt, "rev-parse", "HEAD")
    if work:
        (wt / "a.txt").write_text("faster\n")
    (tmp_path / "plan.md").write_text(f"## Acceptance criteria\n{scope.CRITERION}\n")
    st = store.RunState(
        task_id="3443110d-30", stage="failed", repo="kuhyx/kartka", error=f"{live.STILL_OPEN}: C1"
    )
    st.worktree, st.base_sha = str(wt), base
    st.live_check = {"report_md": REPORT}
    st.extra.update(
        failed_stage="live_check",
        live_fixes=1,
        zero_done_retry=1,
        note_body=body,
        **{revive.LIVE_REVIVES: revive.MAX_LIVE_REVIVES},
    )
    return st


def test_t2687_a_spent_automatic_child_ships_its_work(tmp_path: Path) -> None:
    st = _child(tmp_path)
    assert revive.revive(st, tmp_path, NOW) is True
    assert (st.stage, st.error, st.assignee) == ("checks", None, "claude")
    assert st.extra["partial"] == {"done": [], "open": ["C1"], "deferred": []}
    assert st.extra[revive.LIVE_SHIPPED] == 1
    assert "failed_stage" not in st.extra
    assert "live_fixes" not in st.extra


def test_t2687_it_ships_once(tmp_path: Path) -> None:
    st = _child(tmp_path)
    st.extra[revive.LIVE_SHIPPED] = 1
    assert revive.live_ship(st, tmp_path) is False
    assert st.stage == "failed"


def test_t2687_revives_left_work_on_first(tmp_path: Path) -> None:
    st = _child(tmp_path)
    st.extra[revive.LIVE_REVIVES] = 1
    assert revive.live_ship(st, tmp_path) is False


def test_t2687_kuhys_own_note_and_no_work_stay(tmp_path: Path) -> None:
    mine = _child(tmp_path / "mine", body="Make the reader faster")
    assert revive.live_ship(mine, tmp_path / "mine") is False
    idle = _child(tmp_path / "idle", work=False)
    assert revive.live_ship(idle, tmp_path / "idle") is False
