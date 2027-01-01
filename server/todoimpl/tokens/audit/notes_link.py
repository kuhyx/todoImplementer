"""Link sessions to todo notes; the first rule that yields a note decides.

a: a Bash call ran ``note_claim.sh <id>``; b: a typed prompt names
``todo-images/<uuid>/``; c: the first prompt fuzzy-matches one note;
d: an ``Implement|Continue <handoff>`` session inherits its writer's notes.
"""

from __future__ import annotations

import functools
import re
from collections import Counter
from dataclasses import dataclass
from itertools import chain
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from todoimpl.tokens.audit.notes_backlog import Note
    from todoimpl.tokens.audit.notes_scan import Facts

FUZZY_THRESHOLD = 0.5
MIN_TOKENS = 4
MAX_IMAGE_NOTES = 2
_TOKEN = re.compile(r"[^\W_]{3,}")
_STOP = frozenset(
    [
        "the",
        "and",
        "for",
        "that",
        "this",
        "with",
        "you",
        "are",
        "not",
        "but",
        "have",
        "from",
        "what",
        "when",
        "where",
        "should",
        "would",
        "can",
        "will",
        "just",
        "all",
        "any",
        "its",
        "into",
        "also",
        "then",
        "than",
        "them",
        "they",
        "their",
        "there",
        "was",
        "were",
        "been",
        "being",
        "lets",
        "let",
        "make",
        "made",
        "does",
        "dont",
    ]
)


@dataclass(frozen=True)
class Link:
    """The notes one session worked on and the rule that found them."""

    notes: tuple[str, ...]
    rule: str


@functools.cache
def tokens(text: str) -> frozenset[str]:
    """Normalised content words: lower-case, 3+ letters, no stopwords/digits."""
    return frozenset(t for t in _TOKEN.findall(text.lower()) if t not in _STOP and not t.isdigit())


@functools.cache
def _first_line_tokens(prompt: str) -> frozenset[str]:
    """Tokens of the prompt's first line, computed once per prompt (not per note)."""
    stripped = prompt.strip()
    return tokens(stripped.splitlines()[0] if stripped else "")


class Index:
    """The notes by token, so a prompt is only scored against notes it shares one with.

    A score is the larger of two overlaps: prompt and note body, and the prompt's
    first line and the note title. Scoring each pair took minutes once there were
    thousands of both (token round 2027-01-01); a note without a common token
    scores 0 and can never reach the threshold, so skipping it changes nothing.
    """

    def __init__(self, notes: list[Note]) -> None:
        """Post every note under its body tokens and, when long enough, its title's."""
        self._notes = notes
        self._bodies = [tokens(note.body) for note in notes]
        titles = (tokens(note.title) for note in notes)
        self._titles = [title if len(title) >= MIN_TOKENS else frozenset[str]() for title in titles]
        self._in_body = _postings(self._bodies)
        self._in_title = _postings(self._titles)

    def best(self, prompt: str) -> tuple[float, float, str]:
        """Score, update time and id of the best note; the newer one wins a tie."""
        scores: dict[int, float] = {}
        for wanted, sizes, postings in (
            (tokens(prompt), self._bodies, self._in_body),
            (_first_line_tokens(prompt), self._titles, self._in_title),
        ):
            shared = Counter(chain.from_iterable(postings.get(token, ()) for token in wanted))
            for at, count in shared.items():
                dice = 2 * count / (len(wanted) + len(sizes[at]))
                scores[at] = max(scores.get(at, 0.0), dice)
        ranked = ((value, self._notes[at].updated or 0.0, self._notes[at].id) for at, value in scores.items())
        return max(ranked, default=(0.0, 0.0, ""))


def _postings(token_sets: list[frozenset[str]]) -> dict[str, list[int]]:
    found: dict[str, list[int]] = {}
    for at, token_set in enumerate(token_sets):
        for token in token_set:
            found.setdefault(token, []).append(at)
    return found


def resolve(token: str, ids: Iterable[str]) -> str | None:
    """Return the one note id ``token`` names (full id or unique prefix)."""
    token = token.lower()
    found = [i for i in ids if i.lower().startswith(token)]
    return found[0] if len(found) == 1 else None


def _explicit(facts: Facts, ids: list[str]) -> tuple[str, ...]:
    found = (resolve(token, ids) for token in facts.claims)
    return tuple(dict.fromkeys(i for i in found if i is not None))


def _images(facts: Facts, ids: set[str]) -> tuple[str, ...]:
    known = tuple(i for i in facts.images if i in ids)
    return known if len(known) <= MAX_IMAGE_NOTES else ()


def _fuzzy(facts: Facts, index: Index) -> tuple[str, ...]:
    if facts.handoff or len(tokens(facts.first_prompt)) < MIN_TOKENS:
        return ()
    best = index.best(facts.first_prompt)
    return (best[2],) if best[0] >= FUZZY_THRESHOLD else ()


def _writers(facts: dict[str, Facts]) -> dict[str, tuple[float, str]]:
    first: dict[str, tuple[float, str]] = {}
    for sid, fact in facts.items():
        for rel, stamp in fact.creates.items():
            first[rel] = min(first.get(rel, (stamp, sid)), (stamp, sid))
    return first


def link_all(facts: dict[str, Facts], notes: list[Note]) -> dict[str, Link]:
    """Links per session id, resolved in start order so writers come first."""
    ids = [n.id for n in notes if n.id]
    known = set(ids)
    index = Index(notes)
    rules: tuple[tuple[str, Callable[[Facts], tuple[str, ...]]], ...] = (
        ("a", lambda fact: _explicit(fact, ids)),
        ("b", lambda fact: _images(fact, known)),
        ("c", lambda fact: _fuzzy(fact, index)),
    )
    writers = _writers(facts)
    links: dict[str, Link] = {}
    for sid in sorted(facts, key=lambda s: (facts[s].start, s)):
        fact = facts[sid]
        for rule, find in rules:
            found = find(fact)
            if found:
                links[sid] = Link(found, rule)
                break
        else:
            writer = writers.get(fact.handoff or "")
            if writer and writer[1] != sid and writer[0] <= fact.start:
                inherited = links.get(writer[1])
                if inherited is not None:
                    links[sid] = Link(inherited.notes, "d")
    return links
