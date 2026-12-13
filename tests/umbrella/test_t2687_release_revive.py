"""3443110d-8, 3443110d-35 (kuhyx/tutor): a child whose install found no release of its exact commit ships again."""

from __future__ import annotations

from todoimpl.board import state as store
from todoimpl.umbrella import revive

NO_REL = (
    "pushed and deployed, not on the phone: the CI run is green but no release of kuhyx/tutor targets "
    "06dfe9394f46: none with an .apk named <app>-<x.y.z>-build.<code>.apk (exit 3; Retry waits for GitHub again)"
)


def _failed(error: str) -> store.RunState:
    st = store.RunState(task_id="umbr0003-8", stage="failed", repo="kuhyx/tutor", error=error)
    st.extra.update(failed_stage="shipping")
    return st


def test_t2687_no_release_of_the_exact_commit_ships_again_twice_at_most() -> None:
    st = _failed(NO_REL)
    for n in (1, 2):
        assert revive.release_again(st) is True
        assert (st.stage, st.error, st.extra[revive.RELEASE_REVIVES]) == ("shipping", None, n)
        st.stage, st.error, st.extra["failed_stage"] = "failed", NO_REL, "shipping"
    assert revive.release_again(st) is False


def test_t2687_other_install_failures_stay() -> None:
    st = _failed(
        "pushed and deployed, not on the phone: CI run https://gh/run/7 of release-apk.yml ended failure"
    )
    assert revive.release_again(st) is False
    assert st.stage == "failed"


def test_t2687_red_after_the_rebase_ships_again_once_with_fresh_fix_turns() -> None:
    st = _failed("Checks went red after the rebase on origin/main: pre-commit")
    st.extra["ship_fixes"] = 2
    assert revive.rebase_again(st) is True
    assert (st.stage, st.error, "ship_fixes" in st.extra) == ("shipping", None, False)
    st.stage, st.error, st.extra["failed_stage"] = (
        "failed",
        "Checks went red after the rebase on origin/main: x",
        "shipping",
    )
    assert revive.rebase_again(st) is False
