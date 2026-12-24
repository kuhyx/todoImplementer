"""What changed between two versions of a published node, small enough for a phone's radio.

A board changes once a second in 139 bytes and its node is 296 KB; the sessions change every five in 340 bytes and
theirs is 3.5 MB (2026-12-24: 2.7 GB in one day over mobile data). `diff` names the change, `apply` makes the new
value from the old one, and `app/lib/sync/snap_log.dart` does the same on the phone; both are held to
`contracts/relay-diffs.json`. An operation is one of

- `{"v": value}`: this value instead;
- `{"o": {"s": {key: value}, "r": [key], "d": {key: op}}}`: an object's set, removed and changed members;
- `{"l": {"k": [[from, n] | {"+": item}], "d": {index: op}}}`: a list whose items have ids: runs of old items and new
  ones in the new order (no `k`: the same items), then the changed ones by their new index;
- `{"x": [start, gone, [item]]}`: any other list: `gone` items at `start` make room for new ones.

The order of an object's members is kept too: the page draws some in the order they come.
"""

from __future__ import annotations

import base64
import gzip
import json
from typing import Any, Final

GZIP: Final = 6


def _ids(items: list[Any]) -> list[Any] | None:
    """Return the items' ids when each is an object with its own one."""
    ids = [item.get("id") if isinstance(item, dict) else None for item in items]
    return ids if all(isinstance(i, str) for i in ids) and len(set(ids)) == len(ids) else None


def _object(old: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    if [k for k in old if k in new] + [k for k in new if k not in old] != list(new):
        return {"v": new}
    put: dict[str, Any] = {k: v for k, v in new.items() if k not in old}
    inner: dict[str, Any] = {}
    for key, value in new.items():
        if key in old and (op := diff(old[key], value)) is not None:
            if "v" in op:
                put[key] = value
            else:
                inner[key] = op
    gone = [k for k in old if k not in new]
    return {"o": {name: part for name, part in (("s", put), ("r", gone), ("d", inner)) if part}}


def _by_id(old: list[Any], new: list[Any], was: list[Any], now: list[Any]) -> dict[str, Any]:
    at = {i: n for n, i in enumerate(was)}
    order: list[Any] = []
    inner: dict[str, Any] = {}
    for n, item in enumerate(new):
        start = at.get(now[n])
        if start is None:
            order.append({"+": item})
            continue
        last = order[-1] if order else None
        if isinstance(last, list) and last[0] + last[1] == start:
            last[1] += 1
        else:
            order.append([start, 1])
        if (op := diff(old[start], item)) is not None:
            inner[str(n)] = op
    same = order == [[0, len(old)]]
    return {"l": {name: part for name, part in (("k", None if same else order), ("d", inner)) if part}}


def _splice(old: list[Any], new: list[Any]) -> dict[str, Any]:
    least = min(len(old), len(new))
    start = next((n for n in range(least) if old[n] != new[n]), least)
    end = next((n for n in range(least - start) if old[-1 - n] != new[-1 - n]), least - start)
    return {"x": [start, len(old) - start - end, new[start : len(new) - end]]}


def diff(old: Any, new: Any) -> dict[str, Any] | None:  # noqa: ANN401 - any JSON value
    """Return the operation that makes `new` from `old`; None when they are equal."""
    if type(old) is type(new) and old == new:
        return None
    if isinstance(old, dict) and isinstance(new, dict):
        return _object(old, new)
    if isinstance(old, list) and isinstance(new, list) and old and new:
        was, now = _ids(old), _ids(new)
        return _splice(old, new) if was is None or now is None else _by_id(old, new, was, now)
    return {"v": new}


def apply(op: dict[str, Any], old: Any) -> Any:  # noqa: ANN401 - any JSON value
    """Return the new value; `old` stays as it is and shares what did not change."""
    if "v" in op:
        return op["v"]
    if (change := op.get("o")) is not None:
        gone, inner = set(change.get("r", ())), change.get("d", {})
        new = {k: apply(inner[k], v) if k in inner else v for k, v in old.items() if k not in gone}
        return new | change.get("s", {})
    if (change := op.get("x")) is not None:
        start, gone, items = change
        return [*old[:start], *items, *old[start + gone :]]
    change = op["l"]
    out: list[Any] = []
    for piece in change.get("k", [[0, len(old)]]):
        if isinstance(piece, dict):
            out.append(piece["+"])
        else:
            out += old[piece[0] : piece[0] + piece[1]]
    for index, inner in change.get("d", {}).items():
        out[int(index)] = apply(inner, out[int(index)])
    return out


def dumps(value: object) -> str:
    """Return compact JSON with the members in their own order."""
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def pack(value: object) -> dict[str, str]:
    """Return `value` as one string, zipped (`z`) when that is smaller than its text (`j`).

    A string either way: sealing drops an object's nulls and empty members, and a change to null must arrive.
    """
    text = dumps(value)
    raw = text.encode()
    zipped = base64.b64encode(gzip.compress(raw, GZIP, mtime=0)).decode()
    return {"z": zipped} if len(zipped) < len(raw) else {"j": text}


def unpack(node: dict[str, Any]) -> Any:  # noqa: ANN401 - any JSON value
    """Return what `pack` packed."""
    return json.loads(gzip.decompress(base64.b64decode(node["z"])) if "z" in node else node["j"])
