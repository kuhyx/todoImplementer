"""T2647: every note within 15 KB; a prompt's labels are one task; closed text is emptied in place."""

from __future__ import annotations

from todoimpl import notesize
from todoimpl.board import precheck
from todoimpl.runner.live import DONE_NOTE, OPEN_NOTE, Verdict, followup_body, keep_signatures
from todoimpl.todo_mcp.compact import compact, trim_ticket
from todoimpl.todo_mcp.items import sections
from todoimpl.umbrella import note

PROMPT = "Work through 2 items\n\n## what\nDo it.\n## where\n~/src/x\n## done\n- it works\n## verify\nrun it\n## known\n- a"


def test_t2647_a_prompt_s_labels_are_one_task() -> None:
    assert sections(PROMPT) == []
    assert precheck.has_done_line("intro\n## done\n- the thing")
    assert len(sections("## fix login\nx\n## add logout\ny")) == 2  # real sections still split


def test_t2647_the_cap_is_15_kb_of_utf8() -> None:
    assert notesize.fits("a" * notesize.MAX_BYTES)
    assert not notesize.fits("ą" * (notesize.MAX_BYTES // 2 + 1))


def test_t2647_closed_sections_are_emptied_in_place() -> None:
    body = "## [x] old\nclosed: shipped\nlong text\n" + "z" * 500 + "\n## open\nkeep me"
    out = compact(body)
    assert [(s.title, s.done) for s in sections(out)] == [(s.title, s.done) for s in sections(body)]
    assert "keep me" in out and "z" * 50 not in out and "closed: shipped" in out


def test_t2647_closed_children_keep_place_title_and_signature() -> None:
    body = (
        "Umbrella: per-repo\n- [x] kuhyx/a (aaaa1111)\n- [ ] kuhyx/b (bbbb2222)\n"
        "## kuhyx/a (aaaa1111)\nFix a\n"
        + "d" * 900
        + "\nError-Signature: a:nolimit-x\n## kuhyx/b (bbbb2222)\nFix b\nbody"
    )
    out = compact(body)
    before, after = note.children(body), note.children(out)
    assert [(k.cid, k.done, k.title) for k in before] == [(k.cid, k.done, k.title) for k in after]
    assert "Error-Signature: a:nolimit-x" in out and "d" * 50 not in out and after[1].text == before[1].text


def test_t2647_a_ticket_is_trimmed_but_keeps_its_identity() -> None:
    text = (
        "Fix x\n\nError: "
        + "e" * 5000
        + "\n"
        + "Detail: y\n" * 400
        + "done: fixed\nError-Signature: x:nolimit-1"
    )
    out = trim_ticket(text)
    assert (
        len(out.encode()) <= 1200 and out.startswith("Fix x") and out.endswith("Error-Signature: x:nolimit-1")
    )


def test_t2647_a_follow_up_keeps_the_ticket_signature() -> None:
    assert keep_signatures("x\nError-Signature: a:nolimit-b") == "\n\nError-Signature: a:nolimit-b"
    assert keep_signatures("kuhy's own note") == ""


def test_t2647_a_follow_up_caps_its_live_check_notes() -> None:
    found = Verdict(done=["C1"], open=[("C2", "o" * 5000)], deferred=[], seen={"C1": "d" * 5000})
    body = followup_body(found, ["one", "two"], "abcd1234-0", "Demo")
    assert (
        "d" * DONE_NOTE not in body
        and "o" * OPEN_NOTE not in body
        and len(body) < DONE_NOTE + OPEN_NOTE + 300
    )
