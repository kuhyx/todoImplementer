"""A deploy that met the app's phone lease held elsewhere waits on the ladder, not for kuhy (T2688).

kuhy 2026-12-08, of umbrella 60efce36-0: "fix all warnings here and get this task done". Its tunedeck child's
deploy exited 40 because phone_deploy found com.kuhy.tunedeck's lease held by the child's own live check
(phone_vd, until 19:43); two fix turns could not free it and the child went to Needs you. A held lease is a
wait like exit 52. A failed lease tool (exit 40 with another line) is still the session's to fix.
"""

from __future__ import annotations

import pytest
from todoimpl.board.state import RunState
from todoimpl.runner import retry, shipfix
from todoimpl.runner.deploy import DeployFailedError

HELD = (
    "phone-lease: phone 23181JEGR08034 [pkg:com.kuhy.tunedeck] held by todoimpl:60efce36-1 (phone_vd start)\n"
    "phone_deploy: com.kuhy.tunedeck or the screen is held by another session (exit 40) — wait for it, or ask"
)
BROKEN = "phone_deploy: phone lease tool failed (exit 40): python3 -m python_pkg.phone_lease in /x"


def _child() -> RunState:
    st = RunState(task_id="60efce36-1", stage="shipping", repo="kuhyx/tunedeck")
    st.extra.update(umbrella_round=6)
    return st


def test_t2688_a_held_phone_lease_reruns_later_without_a_fix_turn() -> None:
    st = _child()
    with pytest.raises(retry.RetryLaterError) as later:
        shipfix.heal(st, DeployFailedError.build(shipfix.LEASE_EXIT, HELD), 100.0)
    assert "busy (exit 40)" in later.value.why
    assert "deploy_fixes" not in st.extra
    st.extra["retries"] = shipfix.MAX_DEPLOY_WAITS
    with pytest.raises(DeployFailedError):
        shipfix.heal(st, DeployFailedError.build(shipfix.LEASE_EXIT, HELD), 200.0)


def test_t2688_a_broken_lease_tool_still_goes_to_the_session() -> None:
    st = _child()
    line = shipfix.heal(st, DeployFailedError.build(shipfix.LEASE_EXIT, BROKEN), 100.0)
    assert line.startswith("deploy red, the session fixes it (1/")
