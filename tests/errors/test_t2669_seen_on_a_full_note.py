"""T2669: a sighting on a note over the 15 KB cap counts once, with no write the todo app refuses.

Live (2026-12-05): 04ad52f9-0's one-note held 45 KB (dropped children filed again and again on 11-29/30,
before T2641); the todo app refuses any write of a note over 15 KB, so every 60 s tick logged "count not
updated: body: note is over 15 KB" for artgate-gen and tutor and never stored the count, so it tried again.
"""

from __future__ import annotations

from errfakes import kartka_entry
from loopfakes import World
from todoimpl import notesize
from todoimpl.errors import ledger


def test_t2669_an_over_cap_note_is_not_rewritten_and_the_count_is_kept(world: World) -> None:
    world.entries(kartka_entry(count=2))
    world.tick()
    for note in world.fake.store.notes.values():  # a note already past the cap, as 04ad52f9-0
        note.text += "\n" + "x" * notesize.MAX_BYTES
    world.entries(kartka_entry(count=5))
    world.tick()
    assert world.tools("update_task") == []
    (entry,) = ledger.load(world.rig.root).values()
    assert entry["count"] == 5
    world.tick()  # the count is stored: no second try
    assert world.tools("update_task") == []


def test_t2669_a_note_under_the_cap_still_gets_its_seen_line(world: World) -> None:
    world.entries(kartka_entry(count=2))
    world.tick()
    world.entries(kartka_entry(count=5))
    world.tick()
    (update,) = world.tools("update_task")
    assert "Seen: 5x" in update["body"]
