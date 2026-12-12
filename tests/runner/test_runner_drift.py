"""Upstream drift: a fix that worked, beaten by a release that came out since, spends no check fix."""

from todoimpl.board.state import RunState
from todoimpl.runner import drift

RUFF = "Dependency-freshness gate FAILED: 1 finding(s)\n\n  behind latest stable:\n    pypi:ruff 0.17.6 -> 0.17.7   pyproject.toml:28\n"
RELAY = "  behind latest stable:\n    gittag:rtdb-relay 0.2.3 -> 0.2.4   pyproject.toml:16\n"
FLUTTER = "    toolchain:flutter 3.50.2 -> 3.50.3   .github/workflows/app.yml:26\n    pub:http 1.6.0 -> 1.7.0   app/pubspec.yaml:39\n"


def _st(fixes: int) -> RunState:
    st = RunState(task_id="abcd1234-0", stage="checks")
    st.extra["check_fixes"] = fixes
    return st


def test_findings_read_the_gate_lines_only() -> None:
    assert drift.findings([RUFF, FLUTTER, "FAILED tests/test_x.py::test_y - assert 1 -> 2"]) == {
        "pypi:ruff 0.17.6 -> 0.17.7",
        "toolchain:flutter 3.50.2 -> 3.50.3",
        "pub:http 1.6.0 -> 1.7.0",
    }


def test_a_first_red_counts_and_new_releases_after_a_fix_are_refunded() -> None:
    st = _st(0)
    assert not drift.refund(st, "check_fixes", [RELAY])  # nothing to compare with yet
    st.extra["check_fixes"] = 1  # the fix turn that bumped rtdb-relay
    assert drift.refund(st, "check_fixes", [RUFF])  # relay is gone, ruff is new: that fix worked
    assert (st.extra["check_fixes"], st.extra[drift.COUNT]) == (0, 1)
    st.extra["check_fixes"] = 1
    assert drift.refund(st, "check_fixes", [FLUTTER])
    assert (st.extra["check_fixes"], st.extra[drift.COUNT]) == (0, 2)


def test_the_same_finding_again_counts() -> None:
    st = _st(0)
    drift.refund(st, "check_fixes", [RUFF])
    st.extra["check_fixes"] = 1
    assert not drift.refund(st, "check_fixes", [RUFF + FLUTTER])  # ruff is still behind: the fix did not work
    assert st.extra["check_fixes"] == 1


def test_a_red_with_no_findings_counts() -> None:
    st = _st(0)
    drift.refund(st, "check_fixes", [RUFF])
    st.extra["check_fixes"] = 1
    assert not drift.refund(st, "check_fixes", ["FAILED tests/test_x.py::test_y"])
    assert st.extra["check_fixes"] == 1


def test_refunds_stop_at_the_cap() -> None:
    st = _st(1)
    st.extra[drift.COUNT] = drift.MAX_DRIFT
    st.extra[drift.SEEN] = ["pypi:ruff 0.17.6 -> 0.17.7"]
    assert not drift.refund(st, "check_fixes", [FLUTTER])
    assert st.extra["check_fixes"] == 1
