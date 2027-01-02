from todoimpl.runner import parsing

GRILL = """Some intro.

❓ **Q1** - **Scope**: Which file should change?
It matters for tests.
➡️ hello.txt only

❓ **Q2** - **Style**: Match which file?
➡ main.py

❓ **Q3** plain title line
➡️ yes
stray line after the recommendation
❓ **Q1** - **Scope again**: replaced
➡️ new rec
"""


def test_parse_questions_reads_cards_with_or_without_fe0f() -> None:
    qs = parsing.parse_questions(GRILL)
    assert [(q.id, q.title, q.body, q.recommendation, q.answer) for q in qs] == [
        ("Q1", "Scope again", "replaced", "new rec", None),
        ("Q2", "Style", "Match which file?", "main.py", None),
        ("Q3", "plain title line", "", "yes", None),
    ]
    assert parsing.parse_questions("no questions\n➡️ orphan") == []


def test_parse_criteria_reads_the_acceptance_section() -> None:
    plan = (
        "# Plan\n- not a criterion\n## Acceptance criteria\n- hello.txt exists\n"
        "1. `cat hello.txt` prints hi\n\n## Steps\n- x"
    )
    assert parsing.parse_criteria(plan) == ["hello.txt exists", "`cat hello.txt` prints hi"]
    assert parsing.parse_criteria("## Steps\n- x") == []


def test_parse_criteria_reads_c_numbered_bullets() -> None:
    plan = "## Approach\n- touch x\n## Acceptance criteria\nC1. I run `cat hello.txt`, I see hi\nC2: second\n"
    assert parsing.parse_criteria(plan) == ["I run `cat hello.txt`, I see hi", "second"]


def test_t1110_parse_live_tolerates_real_formats() -> None:
    text = "[x] C1 ran it\n- [X] **C2**: saw it\n* [ ] **C3:** broke\n- [x] C4 - fine\n- [x] C5. dot"
    rows = parsing.parse_live(text)
    assert [(r["criterion"], r["done"]) for r in rows] == [
        ("C1", True),
        ("C2", True),
        ("C3", False),
        ("C4", True),
        ("C5", True),
    ]
    assert [r["note"] for r in rows] == ["ran it", "saw it", "broke", "fine", "dot"]


def test_t1108_parse_live_marks_deferred_rows() -> None:
    rows = parsing.parse_live("- [~] C7: after ship: committed\n- [~] C8: needs phone: tap it")
    assert [(r["criterion"], r["done"], r["deferred"]) for r in rows] == [
        ("C7", False, True),
        ("C8", False, True),
    ]
    assert rows[0]["note"] == "after ship: committed"
