"""T1994: a MANUAL WORK REQUIRED part whose asks kuhy answered is Claude's work again."""

from __future__ import annotations

from repofakes import Rig
from todoimpl.asks.service import AskService
from todoimpl.repotask.ids import repo_card_id
from todoimpl.runner.files import write_json

BODY = """Encrypt it
Done: payloads are encrypted
```ask
choice c1: Key source | *password | keystore
choice c2: tutor client | *out of scope | in scope
```
"""


def _start(card: dict[str, object]) -> dict[str, object]:
    actions = card["actions"]
    assert isinstance(actions, list)
    return next(a for a in actions if a["id"] == "start")


def test_t1995_an_answered_part_with_an_older_run_stays_on_the_repo_card(rig: Rig) -> None:
    repo = rig.repo()
    note = rig.note(repo, "MANUAL WORK REQUIRED: encrypt payloads", BODY)
    write_json(rig.run_dir(f"{note}-0") / "state.json", {"x": 1})  # an older run that counts as in flight
    cid = repo_card_id(repo)
    asks = AskService(rig.cache, rig.sched, rig.world.root)
    asks.take_recommended(cid)
    rig.cache.refresh()
    ids = [c["id"] for c in rig.backend.board()["tasks"]]
    assert f"{note}-0" not in ids  # not split off onto a card whose answers file is empty
    card = rig.card(repo)
    assert [p["state"] for p in card["parts"]] == ["todo"]
    assert _start(card)["enabled"] is True
