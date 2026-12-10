"""T2623: a `Tier: free` umbrella runs no manager; each public child goes through its own pipeline.

Since T2687 (kuhy, 2026-12-08) automatic work never goes on the free models, so a `Tier: free` umbrella (the old
no-limit note) no longer starts while the Claude plan is out: it waits for the plan like any card.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest
from runnerfakes import SHIMS, Env, executable
from schedfakes import IMPL
from tierfakes import Free
from todoimpl.runner import freeok, limits
from umbrellafakes import HEADER, child_text, umbrella_body
from umbrellarig import CARD, NOTE, at_rest, boot

KIDS = (
    ("alpha", "aaaa1111", child_text("Fix alpha", check="true")),
    ("beta", "bbbb2222", child_text("Fix beta", check="true")),
)
LIVE = ({"_fake": "result", "text": "- [x] C1: ran it -> saw it\n- [x] C2: ran `true` -> passed\n\nD: done"},)


def _free_world(world: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    """Plan limited, both repos cached public, the gateway up, claude-free running the fake claude."""
    limits.write_until(world.root, time.time() + 3600)
    cache = Path.home() / ".cache" / "omniroute_offload" / "visibility.json"
    cache.parent.mkdir(parents=True, exist_ok=True)
    seen = {f"kuhyx/{name}": {"visibility": "PUBLIC", "at": time.time()} for name, _, _ in KIDS}
    cache.write_text(json.dumps(seen), encoding="utf-8")
    shim = world.bin / "claude-free"
    executable(shim, f'#!/bin/sh\nexec "{sys.executable}" "{SHIMS / "claude"}" "$@"\n')
    monkeypatch.setenv("TODOIMPL_FREE_CLAUDE", str(shim))
    monkeypatch.setattr(freeok, "gateway_up", lambda: True)


REDS = tuple(
    (
        name,
        key,
        child_text(f"Fix {name}", check="true", extra=f"Error-Signature: {name}:nolimit-0a1b2c3d4{n}"),
    )
    for n, (name, key, _) in enumerate(KIDS)
)


def test_t2687_a_free_tier_umbrella_runs_no_manager_and_its_tickets_never_go_free(
    world: Env, free: Free, monkeypatch: pytest.MonkeyPatch
) -> None:
    _free_world(world, monkeypatch)
    body = umbrella_body(*REDS).replace(HEADER, HEADER.replace("Tier: cheap", "Tier: free"))
    assert not freeok.free_umbrella(body)  # T2687: the free tier never goes free
    sched, client = boot(world, 2, body=body)
    for i in range(2):
        world.script(f"{NOTE}-{i + 1}", *IMPL)
        world.script(f"{NOTE}-{i + 1}", *LIVE)
    try:
        sched.start(CARD)
        time.sleep(1.0)
        assert world.calls() == []  # the plan is out and the free models take nothing: it waits
        limits.write_until(world.root, time.time() - 1)  # the plan is back: the waiting run goes on
        st = at_rest(world, sched, "shipped")
    finally:
        sched.close()
    calls = world.calls()
    assert not [c for c in calls if "Umbrella manager" in str(c["prompt"])]
    assert calls
    assert {c["model"] for c in calls} == {"claude-sonnet-5-5"}  # every automatic ticket on Sonnet
    rec = st.extra["umbrella"]
    assert {c["verdict"] for r in rec["rounds"] for c in r["children"]} == {"direct"}
    assert sorted(client.ticked) == ["aaaa1111-0", "bbbb2222-0"]
    assert [c for c, _ in client.closed] == [CARD]
