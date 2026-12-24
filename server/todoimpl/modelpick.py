"""Which model kuhy pins a card to: the picker's choices and the note that names one (no LLM, plain regex).

A note is a model command only when the whole note is one: an optional verb phrase ("run it on", "rerun on",
"use", "switch to"), then a known model ("claude fable 5.2", "opus", "sonnet 5.5"), or `default`. Anything
else (a version newer than the family's newest, more words, "use sonnet for the classifier") is a normal note.
The pin lives in `state.extra.model_pin` and wins over the role, tier and escalation models until kuhy names
another or `default`.

The choices are the newest model of each family (`modelfeed`: the Anthropic models list, kuhy 2026-12-22: "i
would always want to use newest ones"), so they are functions, never constants. A family named with an older
version ("opus 5.5") or an old pin (`claude-opus-5-5`) means that family's newest (`resolve`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

from todoimpl import modelfeed


@dataclass(frozen=True)
class Model:
    """One model the picker offers: its CLI id, family word, version and short label."""

    id: str
    family: str
    version: str
    label: str


DEFAULT: Final = "default"  # a note's word that drops the pin: the role, tier and escalation rules pick again
# What the roles run unpinned (kuhy, 2026-11-27, T2615: Sonnet, Opus only by a pick); its button says so.
DEFAULT_FAMILY: Final = "sonnet"
PIN: Final = "model_pin"  # state.extra key


def label_of(model_id: str) -> str:
    """Return the short label of a family id (`claude-opus-5-6` -> `Opus 5.6`), else the id itself."""
    found = modelfeed.parse(model_id)
    return model_id if found is None else f"{found[0].capitalize()} {modelfeed.version(model_id)}"


def models() -> tuple[Model, ...]:
    """Return the picker's models: the newest of each family, in `modelfeed.FAMILIES` order."""
    return tuple(
        Model(model_id, family, modelfeed.version(model_id), label_of(model_id))
        for family, model_id in modelfeed.newest_all().items()
    )


def default_model() -> str:
    """Return the id the roles run unpinned: the newest Sonnet."""
    return modelfeed.newest(DEFAULT_FAMILY)


def ids() -> tuple[str, ...]:
    """Return every id a pick may name: the newest of each family and `default`."""
    return (*(m.id for m in models()), DEFAULT)


def known(model_id: str) -> bool:
    """Say whether a posted pick is valid: `default` or any id of a known family (an old one means its newest)."""
    return model_id == DEFAULT or modelfeed.parse(model_id) is not None


_VERB = r"(?:(?:please\s+)?(?:go\s+)?(?:back\s+)?(?:re\s*run|run|re\s*do|redo|do|use|switch|try|go)?"
_VERB += r"(?:\s+(?:it|this|that|the\s+task|the\s+card|again))*\s*)?"
_PREP = r"(?:(?:back\s+)?(?:on|with|to|using|in)\s+)?"
_NAME = r"(?:claude\s+)?(?P<family>fable|opus|sonnet|haiku)(?:\s+(?P<version>\d+(?:[.\s]\d+)?))?"
_DEFAULT = r"(?P<default>(?:the\s+)?default)"
_TAIL = r"(?:\s+model)?(?:\s+(?:again|instead|please|now))*"
COMMAND: Final = re.compile(rf"{_VERB}{_PREP}(?:{_NAME}|{_DEFAULT}){_TAIL}")


def _norm(text: str) -> str:
    """Lower case, hyphens and underscores as spaces, single spaces, no closing punctuation."""
    flat = re.sub(r"[-_\s]+", " ", text.lower()).strip()
    return flat.rstrip(".!? ").strip()


def _known(family: str, version: str | None) -> str | None:
    """Return the newest id of `family` when the version (if any) is its major and not above the newest.

    With Opus 5.6 the newest, `5.6`, `5 6`, `5` and an older `5.5` name it (kuhy: always the newest); `4.1` or
    `5.7` is a normal note.
    """
    found = next(m for m in models() if m.family == family)
    if version is None:
        return found.id
    given = tuple(int(n) for n in re.split(r"[.\s]", version))
    newest = tuple(int(n) for n in found.version.split("."))
    return found.id if given[0] == newest[0] and given <= newest[: len(given)] else None


def parse(text: str) -> str | None:
    """Return the model id the note names, `default`, or None when the note is not a model command."""
    match = COMMAND.fullmatch(_norm(text))
    return None if match is None else _named(match)


# A note may also start with a command and go on ("run it on fable 5.2. Try bolder logos", T2221): a
# run, rerun or switch verb leads it, then a separator: a newline, `.` `,` `;` `:` before a space,
# ` and ` or ` - `.
_LEAD = r"(?:please\s+)?(?:re\s*run|run|switch)(?:\s+(?:it|this|that|the\s+task|the\s+card|again))*\s+"
LEAD: Final = re.compile(rf"{_LEAD}(?:on|with|to|using|in)\s+(?:{_NAME}|{_DEFAULT}){_TAIL}")
SEPARATOR: Final = re.compile(r"\n|[.,;:](?=\s)|\s+and\s+|\s+-\s+")
_REST_START = re.compile(r"^(?:[\s.,;:-]|and\b)+", re.IGNORECASE)


def _named(match: re.Match[str]) -> str | None:
    return DEFAULT if match.group("default") else _known(match.group("family"), match.group("version"))


def command(text: str) -> tuple[str, str] | None:
    """Return (model id or `default`, the rest as a note) when the note is or starts with a model command."""
    if (whole := parse(text)) is not None:
        return whole, ""
    for sep in SEPARATOR.finditer(text):
        rest = _REST_START.sub("", text[sep.start() :]).strip()
        lead = LEAD.fullmatch(_norm(text[: sep.start()]))
        if lead is not None and rest and (model := _named(lead)) is not None:
            return model, rest
    return None


def label(model_id: str) -> str:
    """Return the short label of an id (`claude-sonnet-5-6` -> `Sonnet 5.6`), else the id itself."""
    return label_of(model_id)


def resolve(name: str) -> str:
    """Return the picker id of a model a turn ran on or a pin names, else the name itself.

    A family id or alias ("sonnet", "claude-sonnet-5-5") is that family's newest, so an old pin runs the newest.
    """
    flat = name.lower().removeprefix("claude-").split("-")[0]
    return next((m.id for m in models() if name == m.id or flat == m.family), name)


def choices(usual: str | None = None) -> list[dict[str, str]]:
    """Return the picker's choices (action.schema `choices`): every model; the default one carries a note.

    `usual`: kuhy's temporary default (`runoverride`), which has the note while it is on.
    """
    default = usual or default_model()
    return [{"id": m.id, "label": m.label} | ({"note": "default"} if m.id == default else {}) for m in models()]
