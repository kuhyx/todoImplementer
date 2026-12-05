"""May a card go on the free models now? Never blocks: the engine's queue and the board ask it (T2531).

Repo visibility comes from the cache `free-llm-check-dir` keeps (`~/.cache/omniroute_offload`), the
gateway answer from a probe at most a minute old, run off the caller. Stdlib, fastjson and two import-free
text modules only (`errors.marks`, `umbrella.note`), so the board may import it.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path

from todoimpl import fastjson
from todoimpl.errors.marks import free_ok
from todoimpl.umbrella import note

from . import foreign, freegate

VISIBILITY = Path(".cache") / "omniroute_offload" / "visibility.json"
GATEWAY_TTL = 60.0
_gate: dict[str, float | bool] = {"at": float("-inf"), "up": False}
_lock = threading.Lock()


def public(repo: str | None) -> bool:
    """Say whether `repo` (`owner/name`) is cached as PUBLIC; unknown counts as private."""
    if not repo:
        return False
    try:
        cache = fastjson.loads(fastjson.read_bytes(Path.home() / VISIBILITY))
    except OSError, ValueError:
        return False
    entry = cache.get(repo) if isinstance(cache, dict) else None
    return isinstance(entry, dict) and entry.get("visibility") == "PUBLIC"


def _probe() -> None:
    up = freegate.harness() is not None and freegate.check_gateway()  # a gateway with no harness is no route
    with _lock:
        _gate.update(at=time.monotonic(), up=up)


def gateway_up() -> bool:
    """Return the last gateway answer; a stale one starts a new probe in the background."""
    with _lock:
        stale = time.monotonic() - float(_gate["at"]) > GATEWAY_TTL
        if stale:
            _gate["at"] = time.monotonic()  # claim the probe: a burst of calls starts one
        up = bool(_gate["up"])
    if stale:
        threading.Thread(target=_probe, name="free-gateway-probe", daemon=True).start()
    return up


def free_umbrella(body: str | None) -> bool:
    """Say whether a note is a `Tier: free` umbrella with an open child of a public repo (T2623).

    Such an umbrella runs no Claude manager: each public child's turns go on the free models, so the
    umbrella itself may start while the plan is out. Only the header's boxes are read: a long note's
    state copy is clipped, its header never.
    """
    text = body or ""
    if not note.is_umbrella(text) or note.tier(text) != note.FREE_TIER:
        return False
    return any(mark == " " and public(repo) for repo, _key, mark in note.boxes(text))


def free_text(repo: str | None, body: str | None) -> bool:
    """Say whether a card may go free but for the gateway: public, no app-error ticket but no-limit reds."""
    if foreign.foreign(repo):  # not kuhy's repo: Opus on Claude, never the free models (T2659)
        return False
    return free_umbrella(body) or (public(repo) and free_ok(body or ""))


def may_go_free(repo: str | None, body: str | None) -> bool:
    """Say whether a card of `repo` with this note body may run on the free models now."""
    return free_text(repo, body) and gateway_up()
