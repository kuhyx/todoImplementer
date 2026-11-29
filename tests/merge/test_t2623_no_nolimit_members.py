"""T2623: Haiku never merges a no-limit red: the errors loop keeps them all on one note of its own."""

from mergefakes import Rig
from todoimpl.merge.service import MergeService

RED = "Error: nolimit.red: red\nError-Signature: todoimplementer:nolimit-0a1b2c3d4e"


def test_t2623_a_no_limit_red_is_never_a_merge_member(rig: Rig) -> None:
    rig.sections("kuhyx/a", [("Make a text-free", "x"), ("Fix a: nolimit.red", RED)])
    rig.sections("kuhyx/b", [("Fix b: an app error", "Error-Signature: kartka:02b0d43d9f")])
    service = MergeService(rig.client, rig.cache, rig.root, classifier=lambda _p: "{}", umbrella=rig.create_umbrella)
    rig.cache.refresh()
    titles = {card.title for card in service.eligible()}
    assert "Make a text-free" in titles
    assert "Fix b: an app error" in titles
    assert "Fix a: nolimit.red" not in titles
