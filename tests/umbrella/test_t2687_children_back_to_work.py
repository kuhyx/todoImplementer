"""Umbrella children the board can take on itself never wait for kuhy (T2687, card 60efce36-0).

kuhy 2026-12-08: automatic and umbrella tasks are always running or done. Live, four children of 60efce36-0
sat in Needs you: utils, whose live check judged the rollout into 13 other repos (C1 read "the task
satisfied"); dufs-cloud, whose third live check read "PARTLY FIXED" with the next step named, after its one
fix round and one fresh retry; logo-review, retired into kuhyx/archive after its round took it; and sufler,
whose deploy met a stale systemd unit of phone_deploy's warm gradle daemon (exit 34) and spent its fix turns.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from todoimpl.board import state as store
from todoimpl.runner import live, retry, shipfix
from todoimpl.runner.deploy import DeployFailedError
from todoimpl.umbrella import revive, rounds, scope
from todoimpl.umbrella import store as ustore
from todoimpl.umbrella.run import Umbrella

NOW = 1_800_000_000.0
REPORT = "- [ ] C1: PARTLY FIXED: the queued file lost its read grant; copy it into app storage at queue time."
DAEMON = (
    "starting warm gradle daemon gradle-warm-9_9_3-313d4ee3-s1\n"
    "Failed to start transient service unit: Unit gradle-warm-9_9_3-313d4ee3-s1.service was already loaded\n"
    "phone_deploy: warm gradle daemon failed to start (exit 34)\n"
    "[deploy] FAIL: phone: phone_deploy.sh --stage dart exit 34"
)


def test_t2687_the_plan_judges_this_repos_part_only() -> None:
    kid = SimpleNamespace(text="Logins survive; then roll the lib into the apps", done_check="")
    plan = rounds._plan(kid)  # type: ignore[arg-type]  # noqa: SLF001
    assert scope.CRITERION in plan
    assert scope.OLD not in plan


def test_t2687_rescope_rewrites_an_older_plan_once(tmp_path: Path) -> None:
    (tmp_path / "plan.md").write_text(f"## Acceptance criteria\n{scope.OLD}\nC2. I run `make` and it passes.\n")
    assert scope.rescope(tmp_path) is True
    text = (tmp_path / "plan.md").read_text()
    assert text == f"## Acceptance criteria\n{scope.CRITERION}\nC2. I run `make` and it passes.\n"
    assert scope.rescope(tmp_path) is False
    assert scope.rescope(tmp_path / "missing") is False


def _open_child(tmp_path: Path, **extra: object) -> store.RunState:
    (tmp_path / "plan.md").write_text(f"## Acceptance criteria\n{scope.OLD}\n")
    st = store.RunState(task_id="60efce36-10", stage="failed", repo="kuhyx/dufs-cloud", error=f"{live.STILL_OPEN}: C1")
    st.live_check = {"report_md": REPORT}
    st.extra.update(failed_stage="live_check", live_fixes=1, zero_done_retry=1, **extra)
    return st


def test_t2687_a_still_open_live_check_works_on_from_its_report(tmp_path: Path) -> None:
    st = _open_child(tmp_path)
    assert revive.revive(st, tmp_path, NOW) is True
    assert (st.stage, st.error, st.resume_at) == (retry.PAUSED, None, NOW)
    assert st.extra["resume_stage"] == "implement"
    assert st.extra["failure_tail"] == REPORT
    assert st.extra[revive.LIVE_REVIVES] == 1
    assert "live_fixes" not in st.extra
    assert "zero_done_retry" not in st.extra
    assert scope.CRITERION in (tmp_path / "plan.md").read_text()


def test_t2687_the_live_revives_are_bounded(tmp_path: Path) -> None:
    st = _open_child(tmp_path, **{revive.LIVE_REVIVES: revive.MAX_LIVE_REVIVES})
    assert revive.revive(st, tmp_path, NOW) is False
    assert st.stage == "failed"


def test_t2687_a_live_check_with_no_report_stays(tmp_path: Path) -> None:
    st = _open_child(tmp_path)
    st.live_check = {}
    assert revive.live_again(st, tmp_path, NOW) is False


def test_t2687_a_warm_daemon_that_would_not_start_reruns_later() -> None:
    st = store.RunState(task_id="60efce36-3", stage="shipping", repo="kuhyx/sufler")
    err = DeployFailedError.build(1, DAEMON)
    assert shipfix.busy_deploy(err)
    with pytest.raises(retry.RetryLaterError):
        shipfix.heal(st, err, NOW)
    assert "deploy_fixes" not in st.extra


def test_t2687_settle_drops_a_failed_child_whose_repo_was_retired(tmp_path: Path) -> None:
    kids = {
        "u-1": SimpleNamespace(repo="kuhyx/logo-review", done=False),
        "u-2": SimpleNamespace(repo="kuhyx/sufler", done=False),
        "u-3": SimpleNamespace(repo="kuhyx/utils", done=False),
    }
    stages = {"u-1": "failed", "u-2": "failed", "u-3": "implement"}
    for cid, stage in stages.items():
        store.save(ustore.child_dir(tmp_path, cid), store.RunState(task_id=cid, stage=stage))
    asked: list[str] = []
    fake = SimpleNamespace(kids=kids, run_dir=tmp_path)
    fake._archived = lambda cid: asked.append(cid) or cid == "u-1"  # noqa: SLF001
    Umbrella._drop_retired(fake)  # type: ignore[arg-type]  # noqa: SLF001
    assert asked == ["u-1", "u-2"]  # a running child is never asked
