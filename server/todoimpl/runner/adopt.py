"""Follow a turn through its files: what a restarted server finds, and the tail that reads a stream.

A turn is over when its host wrote `<stem>.exit.json` (checked before the last read, so the read after it sees
the whole stream). A turn whose host is gone with no exit record is lost: the caller takes the "killed" path.
`<stem>.fed` holds the stream offset already shown in the live feed, so an adopted turn replays its stream
into the parser without publishing the feed a second time.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from . import launch, orphans

if TYPE_CHECKING:
    from pathlib import Path


class Detached(BaseException):
    """The server is closing: the follower lets go and leaves the turn running."""


def reap_legacy(run_dir: Path) -> bool:
    """Kill a turn the previous server version (pipe-spawned, no stem) left running: nobody can read it.

    Return whether there was such a record (the turn counts as lost, once).
    """
    rec = orphans.read(run_dir)
    if rec is None or rec.stem is not None:
        return False
    orphans.reap(run_dir)
    return True


def abandon(run_dir: Path) -> None:
    """Stop whatever turn the record names and forget it (a cancel with no drive to do it)."""
    rec = orphans.read(run_dir)
    if rec is None:
        return
    if rec.stem is None:
        orphans.reap(run_dir)
    else:
        launch.handle_for(run_dir, rec).stop()
        orphans.clear(run_dir)
