"""Per-item run state (`<root>/<item id>/state.json`, item id `<id8>-<n>`): dataclasses, parsing, atomic save.

The runner writes it, the board reads it. Keys the board does not know are kept in `extra` so an older reader
survives a newer writer and a load/save cycle never drops them.
"""

from __future__ import annotations

import copy
import fcntl
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from todoimpl import fastjson

from .parse import StateError, choice, item, listed, opt, opt_choice, typed

STAGES = (
    "spec",
    "spec_wait",
    "plan",
    "implement",
    "live_check",
    "checks",
    "gate",
    "shipping",
    "shipped",
    "failed",
    "paused_limit",
    "paused_retry",
    "cancelled",
    "done_manually",
    "term",  # a terminal session (DOCS-term.md)
)
ASSIGNEES = ("human", "claude")
TAGS = ("Q", "A", "R", "D")
FILE = "state.json"
NOTE_BODY_MAX = 20_000


@dataclass
class SpecQuestion:
    """Claude's open question with its recommended answer; `answer` is None until kuhy answers."""

    id: str
    title: str
    body: str = ""
    recommendation: str = ""
    answer: str | None = None


@dataclass
class RunState:
    """Everything the runner records about one task's run."""

    task_id: str
    stage: str
    assignee: str = "claude"
    session_id: str | None = None
    worktree: str | None = None
    branch: str | None = None
    cost_usd: float = 0.0
    spec_questions: list[SpecQuestion] = field(default_factory=list)
    last_tag: str | None = None
    error: str | None = None
    updated: float = 0.0
    repo: str | None = None
    base_sha: str | None = None
    head_sha: str | None = None
    started_at: float | None = None
    resume_at: float | None = None
    auto_ship: bool = False
    sessions: dict[str, Any] = field(default_factory=dict)
    self_check: list[dict[str, Any]] = field(default_factory=list)
    checks: dict[str, Any] | None = None
    live_check: dict[str, Any] | None = None
    skills_loaded: list[str] = field(default_factory=list)
    lesson: dict[str, Any] | None = None
    ship: dict[str, Any] | None = None
    stages: list[dict[str, Any]] = field(default_factory=list)
    note_body: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def open_questions(self) -> list[SpecQuestion]:
        """Return the questions still without an answer."""
        return [q for q in self.spec_questions if q.answer is None]

    def to_dict(self) -> dict[str, Any]:
        """Return the state.json object (required keys always, optional ones when set)."""
        out: dict[str, Any] = dict(self.extra)
        out.update(
            task_id=self.task_id,
            stage=self.stage,
            assignee=self.assignee,
            session_id=self.session_id,
            worktree=self.worktree,
            branch=self.branch,
            cost_usd=self.cost_usd,
            spec_questions=[vars(q).copy() for q in self.spec_questions],
            last_tag=self.last_tag,
            error=self.error,
            updated=self.updated,
        )
        optional = {
            "repo": self.repo,
            "base_sha": self.base_sha,
            "head_sha": self.head_sha,
            "started_at": self.started_at,
            "resume_at": self.resume_at,
            "checks": self.checks,
            "live_check": self.live_check,
            "lesson": self.lesson,
            "ship": self.ship,
            "note_body": self.note_body,
        }
        out.update({key: value for key, value in optional.items() if value is not None})
        listed = {
            "sessions": self.sessions,
            "self_check": self.self_check,
            "skills_loaded": self.skills_loaded,
            "stages": self.stages,
        }
        out.update({key: value for key, value in listed.items() if value})
        if self.auto_ship:
            out["auto_ship"] = True
        return out

    @classmethod
    def from_dict(cls, data: object) -> RunState:
        """Parse a state.json object; raise StateError naming the first bad field."""
        if not isinstance(data, dict):
            msg = "state.json is not a JSON object"
            raise StateError(msg)
        if (fast := _fast(cls, data)) is not None:
            return fast
        known = set(cls.__dataclass_fields__) - {"extra"}
        kwargs: dict[str, Any] = {
            "task_id": typed(data, "task_id", str),
            "stage": choice(data, "stage", STAGES),
            "assignee": choice(data, "assignee", ASSIGNEES),
            "session_id": opt(data, "session_id", str),
            "worktree": opt(data, "worktree", str),
            "branch": opt(data, "branch", str),
            "cost_usd": float(typed(data, "cost_usd", (int, float), 0.0)),
            "spec_questions": [
                item(SpecQuestion, "spec_questions", q) for q in listed(data, "spec_questions")
            ],
            "last_tag": opt_choice(data, "last_tag", TAGS),
            "error": opt(data, "error", str),
            "updated": float(typed(data, "updated", (int, float), 0.0)),
            "repo": opt(data, "repo", str),
            "base_sha": opt(data, "base_sha", str),
            "head_sha": opt(data, "head_sha", str),
            "started_at": opt(data, "started_at", (int, float)),
            "resume_at": opt(data, "resume_at", (int, float)),
            "auto_ship": typed(data, "auto_ship", bool, False),  # noqa: FBT003
            "sessions": typed(data, "sessions", dict, {}),
            "self_check": listed(data, "self_check"),
            "checks": opt(data, "checks", dict),
            "live_check": opt(data, "live_check", dict),
            "skills_loaded": listed(data, "skills_loaded"),
            "lesson": opt(data, "lesson", dict),
            "ship": opt(data, "ship", dict),
            "stages": listed(data, "stages"),
            "note_body": clip_body(opt(data, "note_body", str)),
        }
        kwargs["extra"] = {k: v for k, v in data.items() if k not in known}
        return cls(**kwargs)


_NONE = type(None)
_S, _N, _B, _D, _L = {str}, {int, float, bool}, {bool}, {dict}, {list}  # as `typed` takes them (bool: an int)
# Every field but `extra`: the exact JSON types it takes (null where it reads as absent). `from_dict` tries
# this pass first (a board reads ~550 states); anything off goes the strict way, naming the first bad field.
_FAST: dict[str, frozenset[type]] = {
    **dict.fromkeys(("task_id", "stage", "assignee"), frozenset(_S)),
    **dict.fromkeys(
        ("session_id", "worktree", "branch", "last_tag", "error", "repo"), frozenset({*_S, _NONE})
    ),
    **dict.fromkeys(("base_sha", "head_sha", "note_body"), frozenset({*_S, _NONE})),
    **dict.fromkeys(("cost_usd", "updated"), frozenset(_N)),
    **dict.fromkeys(("started_at", "resume_at"), frozenset({*_N, _NONE})),
    **dict.fromkeys(("spec_questions", "self_check", "skills_loaded", "stages"), frozenset(_L)),
    **dict.fromkeys(("checks", "live_check", "lesson", "ship"), frozenset({*_D, _NONE})),
    "auto_ship": frozenset(_B),
    "sessions": frozenset(_D),
}
_STAGE_SET, _ASSIGNEE_SET, _TAG_SET = frozenset(STAGES), frozenset(ASSIGNEES), frozenset((*TAGS, None))


def _fast(cls: type[RunState], data: dict[str, Any]) -> RunState | None:
    """Parse a well-formed state in one pass, the same RunState `from_dict` builds; None when anything is off.

    A null optional field is passed as None, its default, exactly as the strict reader passes it.
    """
    kwargs = {key: value for key, value in data.items() if key in _FAST}
    if [key for key, value in kwargs.items() if type(value) not in _FAST[key]] or (
        "task_id" not in kwargs
        or kwargs.get("stage") not in _STAGE_SET
        or kwargs.get("assignee") not in _ASSIGNEE_SET
        or kwargs.get("last_tag") not in _TAG_SET
    ):
        return None
    extra = {key: value for key, value in data.items() if key not in _FAST}
    for key in ("cost_usd", "updated"):
        if key in kwargs:
            kwargs[key] = float(kwargs[key])
    for key in ("self_check", "skills_loaded", "stages"):
        if key in kwargs:
            kwargs[key] = list(kwargs[key])
    if "spec_questions" in kwargs:
        try:
            kwargs["spec_questions"] = [
                item(SpecQuestion, "spec_questions", q) for q in kwargs["spec_questions"]
            ]
        except StateError:
            return None
    if "note_body" in kwargs:
        kwargs["note_body"] = clip_body(kwargs["note_body"])
    return cls(**kwargs, extra=extra)


def clip_body(body: str | None) -> str | None:
    """Return the note text cut to NOTE_BODY_MAX, so an oversized note never fails a load."""
    return None if body is None else body[:NOTE_BODY_MAX]


def run_root() -> Path:
    """Return the run root: `$TODOIMPL_HOME` or `~/.cache/todoImplementer`."""
    home = os.environ.get("TODOIMPL_HOME")
    return Path(home) if home else Path.home() / ".cache" / "todoImplementer"


def run_dir(root: Path, task_id: str) -> Path:
    """Return the run dir of an item (its full `<id8>-<index>` id)."""
    return root / task_id


def load(directory: Path | str) -> RunState | None:
    """Return the state in a run dir, None when there is none; raise StateError when it is unreadable."""
    try:
        raw = fastjson.read_bytes(os.path.join(directory, FILE))  # noqa: PTH118 - no Path per state
    except FileNotFoundError:
        return None
    try:
        return RunState.from_dict(fastjson.loads(raw))
    except json.JSONDecodeError as exc:
        msg = f"state.json is not valid JSON: {exc}"
        raise StateError(msg) from exc


# Parsed states by path, for `peek`: (mtime_ns, size, inode) -> the state. `save` replaces the file, so every
# write is a new inode. A board of ~330 runs plus every umbrella child reads ~1,000 states, each second.
_PEEKED: dict[str, tuple[tuple[int, int, int], RunState]] = {}
PEEK_MAX = 20_000


def peek(directory: Path | str) -> RunState | None:
    """Return what `load` returns, parsed once per version of the file. For readers only.

    The caller gets its own RunState, but the lists and dicts inside are shared: build new ones
    (`replace(run, extra={...})`), never change them. A caller that saves the state uses `load`.
    """
    path = os.path.join(directory, FILE)  # noqa: PTH118 - no Path per state
    try:
        st = os.stat(path)  # noqa: PTH116
    except OSError:
        _PEEKED.pop(path, None)
        return load(directory)
    sig = (st.st_mtime_ns, st.st_size, st.st_ino)
    hit = _PEEKED.get(path)
    if hit is None or hit[0] != sig:
        found = load(directory)
        if found is None:
            return None
        if len(_PEEKED) >= PEEK_MAX:
            _PEEKED.clear()
        hit = _PEEKED[path] = (sig, found)
    return copy.copy(hit[1])


def save(directory: Path, state: RunState) -> None:
    """Write state.json atomically (tmp file + os.replace) while holding an exclusive flock."""
    directory.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(state.to_dict(), indent=2, sort_keys=True) + "\n"
    with (directory / ".state.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        tmp = directory / f".{FILE}.{os.getpid()}.tmp"
        with tmp.open("w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        tmp.replace(directory / FILE)
        dir_fd = os.open(directory, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)


def load_runs(root: Path, task_ids: list[str]) -> dict[str, RunState]:
    """Return the run of every task that has one (`peek`: readers only); an unreadable state is a failed run."""
    runs: dict[str, RunState] = {}
    base = os.fspath(root)
    for task_id in task_ids:
        try:
            run = peek(os.path.join(base, task_id))  # noqa: PTH118 - no Path per run
        except StateError as exc:
            run = RunState(task_id=task_id, stage="failed", error=str(exc))
        if run is not None:
            runs[task_id] = run
    return runs
