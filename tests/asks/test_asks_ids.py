"""T2134: a hyphen in an ask id no longer drops the whole block; a dropped block says why."""

from todoimpl.asks.parse import parse_asks

# The reply of card 1d2e8ace-0 (personal-website logo pick): `logo-pick` was rejected, so kuhy saw only
# "Pick one candidate above" with nothing above it.
LOGO = (
    "I can't finish the last step until you pick a logo.\n\n```ask\n"
    "choice logo-pick: Logo for favicon, header mark and og:image | A grid-kuhy | *B k-solo | C wordmark"
    " | D ky-ligature | E glyph | F kr-initials | risk=reversible\n```\n\n"
    "A: Pick one candidate above."
)


def block(*lines: str) -> str:
    return "text\n```ask\n" + "\n".join(lines) + "\n```\nmore"


def test_t2134_a_hyphenated_ask_id_keeps_its_block() -> None:
    (ask,) = parse_asks(LOGO)
    assert ask.id == "logo_pick"
    assert ask.type == "choice"
    assert len(ask.options) == 6
    assert ask.recommended == "B k-solo"


def test_t2134_a_hyphen_and_an_underscore_id_are_the_same_id() -> None:
    assert parse_asks(block("choice a-b: x | *y | z", "choice a_b: x | *y | z")) == []
