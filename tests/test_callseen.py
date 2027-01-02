"""The recorder of the functions that ran (card d524e2ca)."""

from __future__ import annotations

import json
import sys
from typing import TYPE_CHECKING

import pytest
from todoimpl import callseen, notesize

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path


@pytest.fixture
def free() -> Iterator[None]:
    """Free the id before and after: a test of `http.main` may have started the recorder."""
    _free()
    yield
    _free()


def _free() -> None:
    if sys.monitoring.get_tool(callseen.TOOL) is not None:
        sys.monitoring.set_events(callseen.TOOL, 0)
        sys.monitoring.free_tool_id(callseen.TOOL)


@pytest.mark.usefixtures("free")
def test_it_names_what_ran_and_keeps_the_earlier_runs(tmp_path: Path) -> None:
    path = tmp_path / callseen.FILE
    path.write_text('{"old.py:gone": "2027-01-01"}', "utf-8")
    seen = callseen.CallSeen(tmp_path)
    seen.start(every=3600)
    notesize.fits("a")
    json.dumps({})
    seen.save()
    found = json.loads(path.read_text("utf-8"))
    assert found["old.py:gone"] == "2027-01-01"
    assert "notesize.py:fits" in found
    assert not [name for name in found if name.startswith(("/", "json"))]  # only the server's own


@pytest.mark.usefixtures("free")
def test_a_taken_id_leaves_it_off(tmp_path: Path) -> None:
    sys.monitoring.use_tool_id(callseen.TOOL, "other")
    callseen.CallSeen(tmp_path).start()
    assert sys.monitoring.get_tool(callseen.TOOL) == "other"
