"""The umbrella note format (DOCS-umbrella.md): one note holding many per-repo tasks.

    # <title>
    Umbrella: per-repo
    Tier: cheap
    - [ ] kuhyx/<repo> (<orig id8>)      `[x]` done, `[-]` dropped (never runs, e.g. archived repo)
    ## kuhyx/<repo> (<orig id8>)
    <the original note's full text>

or, when every repo gets the same task (an `all_repos` note, 9a979068-0), the text once and no sections:

    Umbrella: per-repo
    Every repo:
    > <the note's full text, quoted>
    - [ ] kuhyx/<repo> (<note id8>)

Pure text functions; nothing here imports another todoimpl module, so the todo-note layer can use them.
"""

from __future__ import annotations

import functools
import itertools
import re
from dataclasses import dataclass

_MARKER = re.compile(r"^Umbrella:\s*per-repo\s*$", re.IGNORECASE)
_TIER = re.compile(r"^Tier:\s*(\S+)\s*$", re.IGNORECASE)
_REPO = r"[A-Za-z0-9][\w.-]*/[\w.-]+"  # `kuhyx/<name>`, or another owner's (Sepci0/codename-game, T2641)
_HEAD = re.compile(rf"^## (?:\[x\] )?(?P<repo>{_REPO}) \((?P<key>[A-Za-z0-9]{{8}}(?:-\d+)?)\)\s*$")
_BOX = re.compile(rf"^- \[(?P<mark>[ xX-])\] (?P<repo>{_REPO}) \((?P<key>[A-Za-z0-9]{{8}}(?:-\d+)?)\)\s*$")
_SCAN = re.compile(r"Scan[^:\n]*:\s*(\d+)\s+items?", re.IGNORECASE)
_CHECK = re.compile(r"^(?:member )?done_check:\s*`?(.*?)`?\s*$", re.IGNORECASE)
_EVERY = "Every repo:"  # the header line before the quoted text every child without a section shares
_FENCE = "```"
FREE_TIER = "free"  # `Tier: free`: no Claude manager, each public child on the free models (T2623)
HAIKU_TIER = "haiku"  # `Tier: haiku`: no Claude manager, each child on Haiku (private repos' errors, T2641)
# `Tier: sonnet`: no Claude manager, each child on Sonnet: the ONE automatic note (kuhy, 2026-12-08, T2687)
SONNET_TIER = "sonnet"
DIRECT_TIERS = frozenset({FREE_TIER, HAIKU_TIER, SONNET_TIER})  # children go straight to their own pipeline
CLAUDE_TIERS = frozenset({HAIKU_TIER, SONNET_TIER})  # direct tiers no free model runs: no gateway check


def _cid(key: str, occ: int) -> str:
    """Return the child id: a merge labels it `abcd1234`, or `abcd1234-2` for a section of a shared note."""
    return key if "-" in key else f"{key}-{occ}"


@dataclass(frozen=True)
class Child:
    """One per-repo task of an umbrella; `key` is the source note's id8, `index` its place in the umbrella.

    `cid` is the child's run id `<umbrella id8>-<index + 1>`: its own namespace, so a child never shares a
    branch, worktree, gate unit or lease with a live card of its source note (merge cuts and renumbers those).
    `label` names the child's checkbox: the source id8 (or card id), `occ` counting repeats of `key`.
    """

    key: str
    occ: int
    repo: str
    index: int
    text: str
    title: str
    scan: int | None
    done_check: str | None
    done: bool
    cid: str = ""
    dropped: bool = False  # `- [-]`: off the umbrella (T1924); `done` is True too

    @property
    def label(self) -> str:
        """Return the checkbox label: `<key>-<occ>`, or the label itself when it already is a card id."""
        return _cid(self.key, self.occ)


def _outside_fences(lines: list[str]) -> list[bool]:
    """Return per line whether it is outside a code fence (a fence line itself counts as inside)."""
    flags, fenced = [], False
    for line in lines:
        if line.lstrip().startswith(_FENCE):
            fenced = not fenced
            flags.append(False)
        else:
            flags.append(not fenced)
    return flags


def _header_end(lines: list[str], open_: list[bool]) -> int:
    """Return the index of the first `## ` heading outside fences (len(lines) when there is none)."""
    return next((i for i, line in enumerate(lines) if open_[i] and line.startswith("## ")), len(lines))


@functools.lru_cache(maxsize=4096)  # pure in the text; each /api/board asks it ~280 times of the same notes
def is_umbrella(body: str) -> bool:
    """Return True when the header (before the first `## ` heading) has the `Umbrella: per-repo` line."""
    lines = body.split("\n")
    open_ = _outside_fences(lines)
    return any(
        open_[i] and _MARKER.match(line.strip()) for i, line in enumerate(lines[: _header_end(lines, open_)])
    )


@functools.lru_cache(maxsize=4096)  # pure in the text, as `is_umbrella`
def tier(body: str) -> str | None:
    """Return the header's `Tier:` value in lower case, None when it has none."""
    lines = body.split("\n")
    open_ = _outside_fences(lines)
    for i, line in enumerate(lines[: _header_end(lines, open_)]):
        found = _TIER.match(line.strip()) if open_[i] else None
        if found:
            return found.group(1).lower()
    return None


def scan_size(text: str) -> int | None:
    """Return the smallest `Scan ...: N items` number in the text, None when it has none."""
    scans = [int(s) for s in _SCAN.findall(text)]
    return min(scans) if scans else None


def _title(text: str, repo: str) -> str:
    """Return the first non-empty line of the original text without markdown heading marks."""
    for line in text.split("\n"):
        if line.strip():
            return line.strip().lstrip("#").strip() or repo
    return repo


def _boxes(lines: list[str], open_: list[bool], end: int) -> list[tuple[int, str, str]]:
    """Return (line, key, mark) of every header checkbox, in order."""
    out = []
    for i, line in enumerate(lines[:end]):
        found = _BOX.match(line.strip()) if open_[i] else None
        if found:
            out.append((i, found.group("key"), found.group("mark")))
    return out


def boxes(body: str) -> list[tuple[str, str, str]]:
    """Return (repo, label key, mark) of every header checkbox, in order; mark ` ` is open."""
    lines = body.split("\n")
    open_ = _outside_fences(lines)
    out = []
    for i, line in enumerate(lines[: _header_end(lines, open_)]):
        found = _BOX.match(line.strip()) if open_[i] else None
        if found:
            out.append((found.group("repo"), found.group("key"), found.group("mark").lower()))
    return out


def add_children(body: str, new: list[tuple[str, str, str]]) -> str:
    """Return the body with each (repo, label, text) appended: its box after the last one, its section last.

    Positions of the children already there hold (their run ids are positional). A label already used counts
    as a repeat (`occ`), matched by order on both sides, so boxes and sections stay paired.
    """
    if not new:
        return body
    lines = body.rstrip("\n").split("\n")
    open_ = _outside_fences(lines)
    end = _header_end(lines, open_)
    found = _boxes(lines, open_, end)
    at = found[-1][0] + 1 if found else end
    boxes = [f"- [ ] {repo} ({label})" for repo, label, _text in new]
    sections = [line for repo, label, text in new for line in (f"## {repo} ({label})", text.strip())]
    return "\n".join([*lines[:at], *boxes, *lines[at:], *sections])


def every_repo(text: str, repos: list[str], label: str) -> str:
    """Return the body of an umbrella whose repos all get `text`: the text once, quoted, then a box per repo.

    A section per repo repeated it 57 times: a 638-byte note became a 40 KB write, which the todo app refused
    as "note is over 15 KB" (kuhy, 2026-12-24, 9a979068-0). Quoted, no line of it reads as a heading or a box.
    """
    quoted = [f"> {line}".rstrip() for line in text.strip().split("\n")]
    return "\n".join(["Umbrella: per-repo", _EVERY, *quoted, *(f"- [ ] {repo} ({label})" for repo in repos)])


def _shared(lines: list[str]) -> str:
    """Return the text quoted under the `Every repo:` header line, unquoted; "" when the header has none."""
    at = next((i for i, line in enumerate(lines) if line.strip() == _EVERY), len(lines))
    quoted = itertools.takewhile(lambda line: line.startswith(">"), lines[at + 1 :])
    return "\n".join(line[1:].removeprefix(" ") for line in quoted)


def _parts(lines: list[str], open_: list[bool]) -> list[tuple[str, str, str]]:
    """Return (repo, label key, text) per child: its `## ` section, or its box when all share one text."""
    heads = [(i, m) for i, line in enumerate(lines) if open_[i] and (m := _HEAD.match(line))]
    if not heads:
        shared = _shared(lines[: _header_end(lines, open_)])
        return [(repo, key, shared) for repo, key, _mark in boxes("\n".join(lines))] if shared else []
    stops = [at for at, _ in heads[1:]] + [len(lines)]
    return [
        (head.group("repo"), head.group("key"), "\n".join(lines[at + 1 : stop]).strip())
        for (at, head), stop in zip(heads, stops, strict=True)
    ]


def children(body: str, umbrella: str = "") -> list[Child]:
    """Return the children in file order (`umbrella`, the note id8, names their run ids); done = ticked."""
    lines = body.split("\n")
    open_ = _outside_fences(lines)
    marks = _boxes(lines, open_, _header_end(lines, open_))
    seen: dict[str, int] = {}
    found = []
    for n, (repo, key, text) in enumerate(_parts(lines, open_)):
        check = next((m.group(1) for line in text.split("\n") if (m := _CHECK.match(line.strip()))), None)
        occ = seen[key] = seen.get(key, -1) + 1
        same = [mark for _, k, mark in marks if k == key]
        mark = same[occ] if occ < len(same) else " "
        found.append(
            Child(
                key,
                occ,
                repo,
                n,
                text,
                _title(text, repo),
                scan_size(text),
                check or None,
                mark != " ",
                f"{umbrella}-{n + 1}",
                mark == "-",
            )
        )
    return found


def ordered(kids: list[Child]) -> list[Child]:
    """Order easiest first: smallest `Scan ...: N items` number, else shortest text; ties keep file order."""
    return sorted(
        kids, key=lambda c: (c.scan is None, c.scan or 0, len(c.text) if c.scan is None else 0, c.index)
    )


def tick(body: str, cid: str, mark: str = "x") -> str:
    """Return the body with child `cid`'s open header checkbox set to `mark` (`x` done, `-` dropped)."""
    lines = body.split("\n")
    open_ = _outside_fences(lines)
    seen: dict[str, int] = {}
    for i, key, _ in _boxes(lines, open_, _header_end(lines, open_)):
        seen[key] = seen.get(key, -1) + 1
        if _cid(key, seen[key]) == cid:
            lines[i] = lines[i].replace("[ ]", f"[{mark}]", 1)
    return "\n".join(lines)


def append_to_child(body: str, index: int, extra: list[str]) -> str:
    """Return the body with `extra` lines at the end of the `index`-th child's section (T2687's twins)."""
    lines = body.split("\n")
    open_ = _outside_fences(lines)
    heads = [i for i, line in enumerate(lines) if open_[i] and _HEAD.match(line)]
    if index >= len(heads):
        return body
    end = heads[index + 1] if index + 1 < len(heads) else len(lines)
    while end > heads[index] + 1 and not lines[end - 1].strip():
        end -= 1
    return "\n".join([*lines[:end], *extra, *lines[end:]])
