"""Send, new and stop: a phone or page turn in one of kuhy's sessions (DOCS-sessions-talk.md).

A turn is `claude -p <text> --resume <id>` (new: `--session-id <fresh uuid>`, so the id is known before
Claude writes anything) in the session's own cwd (new: the repo's own checkout `~/src/<name>`, never a board
worktree). It runs with kuhy's normal claude setup, as a hand session does: none of the board's lean flags
(`--system-prompt ""`, strict MCP, `--setting-sources`, the lean env, the trim proxy). The board's rules that
still hold: the session's last model (new: the body's), `claude.turn_env` (build-queue shims, the card slice
and user base), the board's permission mode (`runner/policy.py`), and a transient unit in the capped board
slice through the board's own launcher (`runner/launch.start`, the turn host). Its files go to
`<run root>/sess-<id8>/` with the run-dir layout the usage page scans, so its cost is listed like a card's.

Images are checked and copied to `<run dir>/inbox/` like Send to Claude's, and their paths follow kuhy's
text (`noteimages.legend`). The guard (`sendguard.py`) is asked again under one lock right before the
launch, so two sends can never both pass the cap.

A session whose interactive claude runs in a pane of the board's tmux (a card's `ti-<card>`, or `ti-s-<id8>`)
starts no turn: the text is typed into that pane as kuhy types (`term/keys.send`: a paste, then Enter; mid-turn
Claude Code queues it), so the app talks to it as to any other session (kuhy, 2026-12-14). A session of another
device takes the text there (`remote.py`).
"""

from __future__ import annotations

import threading
import time
import uuid
from pathlib import Path
from typing import TYPE_CHECKING, Any

from todoimpl import modelfeed
from todoimpl.board.clone import src_root
from todoimpl.board.state import run_root
from todoimpl.newtask import noteimages, uploads
from todoimpl.runner import claude, launch, orphans, policy
from todoimpl.runner.files import NeedsYouError
from todoimpl.term import asking, keys

from . import api, devices, live, mark, markstore, phonestore, remote, sendguard, takeover, where
from .chain import Chains
from .result import MutationResult

if TYPE_CHECKING:
    from .parse import Session

LOCK = threading.Lock()
ROLE = "session"
# Kept out of a phone turn's env: the board's lean switches (CLAUDE.md, memory, git notes) and its trim proxy.
DROPPED_ENV = frozenset(claude.LEAN_ENV)
TRIM_OFF = {"TODOIMPL_TRIM": "0"}
now = time.time  # the clock, a seam for tests


def run_dir_of(session_id: str) -> Path:
    """Return `<run root>/sess-<id8>`: where a session's phone and page turns keep their files."""
    return run_root() / f"sess-{session_id[:8]}"


def prompt_of(
    text: str, images: tuple[noteimages.Ref, ...], folder: Path
) -> tuple[str, list[noteimages.Picture]]:
    """Return kuhy's text with the attached images' paths after it; raise ImageError on a bad image."""
    pictures = list(noteimages.resolve(images, uploads.root()))
    paths = noteimages.write(pictures, folder / "inbox", f"{time.time_ns() // 1_000_000}-")
    legend = noteimages.legend(paths)
    return (f"{text}\n\n{legend}" if legend else text), pictures


def argv(prompt: str, session_id: str, model: str | None, *, new: bool) -> list[str]:
    """Return the claude command of one turn (kuhy's own setup, the board's permission mode)."""
    found = [claude.claude_bin(), "-p", prompt, "--output-format", "stream-json", "--verbose"]
    found += ["--permission-mode", policy.load().permission_mode]
    found += ["--model", modelfeed.cli(model)] if model else []
    found += ["--session-id", session_id] if new else ["--resume", session_id]
    return found


def _env(run_dir: Path) -> dict[str, str]:
    """Return the turn's env: `claude.turn_env` for the run dir, without the board's lean switches."""
    env = claude.turn_env(run_dir / "wt")  # turn_env names the card after the worktree's parent: sess-<id8>
    return {k: v for k, v in env.items() if k not in DROPPED_ENV} | TRIM_OFF


def _launch(session_id: str, cwd: str, command: list[str]) -> tuple[orphans.Record, Path, str]:
    """Start the turn host as a transient unit; return the record (NeedsYouError when it cannot start)."""
    folder = run_dir_of(session_id)
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"{ROLE}-{now():.3f}"
    inv = claude.Invocation(tuple(command), _env(folder), Path(cwd), route="plan", peer=False)
    return launch.start(folder, stem, ROLE, inv), folder, stem


def _unmark(session_id: str) -> None:
    """Drop a hand mark: a session kuhy sends to again is open again."""
    path = api.marks_path()
    marks = markstore.read_marks(path)
    if marks.pop(session_id, None) is not None:
        mark.write_marks(path, marks)


def _run(  # noqa: PLR0913 - one launch and its store row
    session_id: str, cwd: str, text: str, images: tuple[noteimages.Ref, ...], model: str | None, *, new: bool
) -> MutationResult:
    """Write the images, start the turn and record it; the caller holds LOCK and passed the guard."""
    folder = run_dir_of(session_id)
    try:
        prompt, pictures = prompt_of(text, images, folder)
    except noteimages.ImageError as exc:
        return MutationResult(False, False, str(exc), session=session_id)
    command = argv(prompt, session_id, model, new=new)
    try:
        rec, folder, stem = _launch(session_id, cwd, command)
    except (NeedsYouError, OSError) as exc:
        return MutationResult(False, False, "Could not start the turn.", stderr=str(exc), session=session_id)
    noteimages.release(pictures)
    row: dict[str, Any] = {
        "origin": phonestore.VIA.get(),
        "unit": rec.unit,
        "run_dir": str(folder),
        "stem": stem,
        "state": phonestore.RUNNING,
        "reason": None,
        "started": now(),
        "ended": None,
        "seen": False,
        "cwd": cwd,
        "model": model,
    }
    if new:
        row["prompt"] = text
    phonestore.put(session_id, row)
    _unmark(session_id)
    return MutationResult(True, False, "Turn started.", argv=tuple(command), session=session_id)


def _refused(reason: str, session_id: str | None) -> MutationResult:
    return MutationResult(False, True, reason, stderr=reason, session=session_id)


def send(session_id: str, text: str, images: tuple[noteimages.Ref, ...] = ()) -> MutationResult:
    """Send `text` into a listed session as a new turn, unless the guard refuses; another device's takes it there."""
    sessions = api.scan_all()
    session = sessions.get(session_id)
    if session is None:
        return _refused(f"No session {session_id}.", session_id)
    if devices.of(session.path) is not None:
        return _send_away(session, text, images)
    with LOCK:
        ctx = sendguard.context(live.running())
        continued = Chains(sessions).continued_by(session_id)
        reason = sendguard.reason(session, ctx, continued["title"] if continued else None)
        if reason is not None:
            _note_refused(session_id, reason, ctx.rows.get(session_id))
            return _refused(reason, session_id)
        if (pane := ctx.pane(session_id)) is not None:
            return _type(session_id, pane, text, images, ctx.rows.get(session_id))
        if session_id in ctx.live:  # in his own terminal, doing nothing: the board takes it over (takeover.py)
            return _take(session, ctx, text, images)
        return _run(
            session_id, session.cwd, text, images, _model(session, ctx.rows.get(session_id)), new=False
        )


def _send_away(session: Session, text: str, images: tuple[noteimages.Ref, ...]) -> MutationResult:
    """Send into a session of another device (`remote.py`); a refusal marks its tile, as for one of this PC."""
    try:
        result = remote.send(session, text, images)
    except noteimages.ImageError as exc:
        return MutationResult(False, False, str(exc), session=session.id)
    row = phonestore.load().get(session.id)
    if not result.ok:
        _note_refused(session.id, result.summary, row)
        return result
    if row is not None and row.get("state") == phonestore.FAILED:  # an old refusal no longer marks its tile
        row.update(state=phonestore.ENDED, reason=None, seen=True)
        phonestore.put(session.id, row)
    _unmark(session.id)
    return result


def _type(
    session_id: str, pane: str, text: str, images: tuple[noteimages.Ref, ...], row: dict[str, Any] | None
) -> MutationResult:
    """Type the prompt into the board pane the session's claude runs in; the caller holds LOCK."""
    try:
        prompt, pictures = prompt_of(text, images, run_dir_of(session_id))
    except noteimages.ImageError as exc:
        return MutationResult(False, False, str(exc), session=session_id)
    try:
        keys.send(pane, prompt)
        asking.dismiss(pane)  # else it waits behind a prompt, whose 2 minutes it just started again
    except (RuntimeError, OSError) as exc:
        return MutationResult(
            False, False, "Could not type into its terminal.", stderr=str(exc), session=session_id
        )
    noteimages.release(pictures)
    if row is not None and row.get("state") == phonestore.FAILED:  # an old refusal no longer marks its tile
        row.update(state=phonestore.ENDED, reason=None, seen=True)
        phonestore.put(session_id, row)
    _unmark(session_id)
    return MutationResult(True, False, "Sent.", session=session_id)


def _take(session: Session, ctx: sendguard.Context, text: str, images: tuple[noteimages.Ref, ...]) -> MutationResult:
    """Take the claude in his own terminal over into the board's tmux with the prompt; the caller holds LOCK."""
    place = ctx.places.get(session.id)
    terminal = place.terminal if place is not None else where.OTHER
    try:
        prompt, pictures = prompt_of(text, images, run_dir_of(session.id))
    except noteimages.ImageError as exc:
        return MutationResult(False, False, str(exc), session=session.id)
    try:
        done = takeover.move(session.id, session.cwd, ctx.pids[session.id], terminal, prompt)
    except (RuntimeError, OSError, KeyError) as exc:
        reason = str(exc) or f"it runs in {terminal} on the PC: type there"
        _note_refused(session.id, reason, ctx.rows.get(session.id))
        return _refused(reason, session.id)
    noteimages.release(pictures)
    row = ctx.rows.get(session.id)
    if row is not None and row.get("state") == phonestore.FAILED:
        row.update(state=phonestore.ENDED, reason=None, seen=True)
        phonestore.put(session.id, row)
    _unmark(session.id)
    return MutationResult(True, False, done, session=session.id)


def _note_refused(session_id: str, reason: str, row: dict[str, Any] | None) -> None:
    """Keep a refused send as the session's failed turn, so its tile's failure glyph names why.

    A send queued offline is refused on delivery with no sheet open to say so (C18). A running turn keeps its
    row: the refusal is that it runs. The row is seen, so the session is not "waiting for you"; the next send
    that starts replaces it.
    """
    if row is not None and row.get("state") == phonestore.RUNNING:
        return
    at = now()
    phonestore.put(
        session_id,
        {
            "origin": phonestore.VIA.get(),
            "state": phonestore.FAILED,
            "reason": reason[: phonestore.REASON_CHARS],
            "started": at,
            "ended": at,
            "seen": True,
        },
    )


def _model(session: Session, row: dict[str, Any] | None) -> str | None:
    if session.model:
        return session.model
    return row.get("model") if row is not None and isinstance(row.get("model"), str) else None


def new(repo: str, model: str, text: str, images: tuple[noteimages.Ref, ...] = ()) -> MutationResult:
    """Start a new session in the repo's own checkout on `model` with `text` as its first prompt."""
    checkout = src_root() / repo.split("/", 1)[1]
    if not checkout.is_dir():
        return _refused(f"no checkout of {repo} at {checkout}", None)
    with LOCK:
        ctx = sendguard.context({})
        reason = sendguard.start_reason(ctx)
        if reason is not None:
            return _refused(reason, None)
        return _run(str(uuid.uuid4()), str(checkout), text, images, model, new=True)


def stop(session_id: str) -> MutationResult:
    """Stop the phone or page turn running in the session; its transcript keeps what was written."""
    with LOCK:
        rows = phonestore.settle()
        row = rows.get(session_id)
        if row is None or row["state"] != phonestore.RUNNING:
            return _refused("no phone or page turn runs in it", session_id)
        handle = launch.Handle(Path(row["run_dir"]), str(row["stem"]), row.get("unit"))
        handle.stop()
        row.update(state=phonestore.STOPPED, reason=None, ended=now(), seen=True)
        phonestore.put(session_id, row)
    return MutationResult(True, False, "Turn stopped.", session=session_id)
