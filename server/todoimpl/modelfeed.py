"""The newest Claude model of each family, read off the Anthropic models list instead of a hardcoded id.

kuhy (2026-12-22): "afaik opus 5.6 is available, todo implementer hardcodes those models, i would always want
to use newest ones". `newest(family)` is the highest version of fable, opus, sonnet or haiku that either the
last good `GET /v1/models` (cached in `<run root>/models.json`) or `BUILTIN` names, so a stale or missing
cache never goes below the ids the code knew when it was written. `start()` (the server) refreshes the cache
on a daemon thread every `TTL_S`; a failed fetch (no key, no internet) keeps the old file and retries after
`RETRY_S`. Every other process (credit REPL, hooks, CLIs) only reads the file. No call costs tokens.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from typing import TYPE_CHECKING, Final

from todoimpl.apikey import store
from todoimpl.apikey.verify import API_VERSION, MODELS_URL, Transport, urllib_transport
from todoimpl.atomic import write_text
from todoimpl.board.state import run_root

if TYPE_CHECKING:
    from pathlib import Path

FAMILIES: Final = ("fable", "opus", "sonnet", "haiku")  # the picker's order
# The newest of each family the code knew (2026-12-22, /v1/models); the feed only ever goes above these.
BUILTIN: Final = ("claude-fable-5-2", "claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5")
FILE: Final = "models.json"
TTL_S: Final = 6 * 3600.0
RETRY_S: Final = 600.0
ID: Final = re.compile(r"claude-(?P<family>[a-z]+)-(?P<major>\d+)(?:-(?P<minor>\d{1,2}))?(?:-(?P<date>\d{8}))?")

_memo: dict[str, tuple[float, tuple[str, ...]]] = {}
_picked: dict[tuple[str, ...], dict[str, str]] = {}
_lock = threading.Lock()


def parse(model_id: str) -> tuple[str, tuple[int, int]] | None:
    """Return (family, (major, minor)) of an id such as `claude-opus-5-6`, None for any other name."""
    match = ID.fullmatch(model_id)
    if match is None or match.group("family") not in FAMILIES:
        return None
    return match.group("family"), (int(match.group("major")), int(match.group("minor") or 0))


def version(model_id: str) -> str:
    """Return the dotted version of an id (`claude-opus-5-6` -> `5.6`), '' when it is not a family id."""
    found = ID.fullmatch(model_id)
    if found is None:
        return ""
    return found.group("major") + (f".{found.group('minor')}" if found.group("minor") else "")


def path(root: Path | None = None) -> Path:
    """Return the cache file: `<run root>/models.json`."""
    return (root or run_root()) / FILE


def listed(root: Path | None = None) -> tuple[str, ...]:
    """Return the ids of the last good fetch (empty when there is none), re-read only when the file changes."""
    file = path(root)
    try:
        mtime = file.stat().st_mtime
    except OSError:
        return ()
    key = str(file)
    with _lock:
        if (hit := _memo.get(key)) is not None and hit[0] == mtime:
            return hit[1]
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
        ids = tuple(str(m["id"]) for m in data["models"] if isinstance(m, dict) and "id" in m)
    except OSError, ValueError, KeyError, TypeError:
        ids = ()
    with _lock:
        _memo[key] = (mtime, ids)
    return ids


def newest_all(root: Path | None = None) -> dict[str, str]:
    """Return {family: newest id} for every family, the cache and `BUILTIN` together (a copy: callers may edit it)."""
    ids = listed(root)
    if (hit := _picked.get(ids)) is not None:  # every card's picker asks on each board read
        return dict(hit)
    best: dict[str, tuple[tuple[int, int], str]] = {}
    for model_id in (*BUILTIN, *ids):
        if (found := parse(model_id)) is not None:
            family, ver = found
            if family not in best or ver > best[family][0]:
                best[family] = (ver, model_id)
    picked = {family: best[family][1] for family in FAMILIES if family in best}
    with _lock:
        _picked.clear()  # one list is current; an old one is never asked for again
        _picked[ids] = picked
    return dict(picked)


def newest(family: str, root: Path | None = None) -> str:
    """Return the newest id of `family` (fable, opus, sonnet, haiku); KeyError for an unknown family."""
    return newest_all(root)[family]


def upgrade(model_id: str, root: Path | None = None) -> str:
    """Return the newest id of the family `model_id` belongs to (`claude-opus-5-5` -> `claude-opus-5-6`).

    An alias (`opus`) or any name that is not a family id passes through: the CLI resolves those itself.
    """
    found = parse(model_id)
    return newest_all(root)[found[0]] if found is not None else model_id


def cli(model: str, root: Path | None = None) -> str:
    """Return the `--model` a claude launch gets: a family alias (`sonnet`) or id as that family's newest id.

    The board keeps its role aliases (`runner/claude.ROLE_MODELS`, tiers); only the command line names the
    newest id, so a turn never runs whatever older model the installed CLI's alias still points at.
    """
    return newest_all(root)[model] if model in FAMILIES else upgrade(model, root)


def fetch(key: str, transport: Transport = urllib_transport, *, timeout: float = 10.0) -> list[dict[str, str]]:
    """Return the `{id, created_at}` of every model the key sees; OSError on any failure (never shows the key)."""
    url = (os.environ.get("TODOIMPL_MODELS_URL") or MODELS_URL) + "?limit=1000"
    try:
        code, body = transport(url, {"x-api-key": key, "anthropic-version": API_VERSION}, timeout)
    except Exception as exc:  # noqa: BLE001 - http.client errors and the like: a failed fetch
        raise OSError(type(exc).__name__) from None
    if code != 200:  # noqa: PLR2004
        raise OSError(f"HTTP {code}")
    try:
        data = json.loads(body)["data"]
        return [{"id": str(m["id"]), "created_at": str(m.get("created_at", ""))} for m in data]
    except (ValueError, KeyError, TypeError) as exc:
        raise OSError(f"unreadable models list: {type(exc).__name__}") from None


def refresh(root: Path | None = None, transport: Transport = urllib_transport, now: float | None = None) -> bool:
    """Fetch the list into the cache file; False (the old file stays) with no key or on any failure."""
    key = store.read_key()
    if key is None:
        return False
    try:
        models = fetch(key, transport)
    except OSError:
        return False
    if not any(parse(m["id"]) for m in models):
        return False  # an empty or foreign list would only fall back to BUILTIN: keep the last good one
    stamp = time.time() if now is None else now
    write_text(path(root), json.dumps({"fetched": stamp, "models": models}, indent=1) + "\n")
    return True


def age(root: Path | None = None, now: float | None = None) -> float | None:
    """Return the seconds since the last good fetch, None when there is none."""
    try:
        fetched = float(json.loads(path(root).read_text(encoding="utf-8"))["fetched"])
    except OSError, ValueError, KeyError, TypeError:
        return None
    return (time.time() if now is None else now) - fetched


def tick(root: Path | None = None, transport: Transport = urllib_transport, now: float | None = None) -> float:
    """Refresh when the cache is missing or older than `TTL_S`; return the seconds to sleep before the next tick."""
    old = age(root, now)
    if old is not None and old < TTL_S:
        return TTL_S - old
    return TTL_S if refresh(root, transport, now) else RETRY_S


def start(root: Path | None = None) -> threading.Thread:
    """Keep the cache fresh on a daemon thread for as long as the server runs."""

    def loop() -> None:
        while True:
            try:
                wait = tick(root)
            except Exception:  # noqa: BLE001 - a bad file or disk error: try again later, never kill the server
                wait = RETRY_S
            time.sleep(max(wait, 1.0))

    thread = threading.Thread(target=loop, name="model-feed", daemon=True)
    thread.start()
    return thread
