"""What changed between two JSON values, small enough to send in place of the new one.

The sessions node is 2.6 MB and moves every 9 s, by a few fields of a few rows: the phone read 1.4 GB an
hour, and the radio took most of the app's battery (kuhy, 2026-12-24). A patch is itself JSON, one of:

- `[0, value]`: the new value;
- `[1, {key: patch}, [removed keys]]`: an object, the keys not named stay;
- `[2, [op, ...]]`: a list, built op by op: `[i, n]` takes n items of the old list from i on, `[i, patch]`
  takes the old item i changed by a patch, `[value]` is a new item.

`app/lib/sync/treediff.dart` applies them; both sides test `contracts/treediff-cases.json`.
"""

from __future__ import annotations

from typing import Any, Final

REPLACE: Final = 0
OBJECT: Final = 1
LIST: Final = 2
IDS: Final = ("id", "card", "key", "name")  # what names a row, in this order


def diff(old: Any, new: Any) -> list[Any] | None:  # noqa: ANN401 - any JSON value
    """Return the patch that turns `old` into `new`, or None when they are the same."""
    if _same(old, new):
        return None
    if isinstance(old, dict) and isinstance(new, dict):
        if [k for k in old if k in new] + [k for k in new if k not in old] != list(new):
            return [REPLACE, new]  # a patch cannot move a key
        changed = {k: [REPLACE, v] if k not in old else diff(old[k], v) for k, v in new.items()}
        return [OBJECT, {k: p for k, p in changed.items() if p is not None}, [k for k in old if k not in new]]
    if isinstance(old, list) and isinstance(new, list) and old and new:
        return [LIST, _ops(old, new)]
    return [REPLACE, new]


def apply(old: Any, patch: list[Any] | None) -> Any:  # noqa: ANN401 - any JSON value
    """Return `old` changed by `patch`; what did not change is shared with `old`, never copied."""
    if patch is None:
        return old
    if patch[0] == REPLACE:
        return patch[1]
    if patch[0] == OBJECT:
        gone = set(patch[2])
        out = {k: v for k, v in old.items() if k not in gone}
        for key, sub in patch[1].items():
            out[key] = apply(old.get(key), sub)
        return out
    if patch[0] != LIST:
        msg = f"unknown patch kind {patch[0]!r}"
        raise ValueError(msg)
    items: list[Any] = []
    for op in patch[1]:
        if len(op) == 1:
            items.append(op[0])
        elif isinstance(op[1], int):
            if not 0 <= op[0] <= op[0] + op[1] <= len(old):
                msg = "the patch reads past the old list"
                raise ValueError(msg)
            items += old[op[0] : op[0] + op[1]]
        else:
            items.append(apply(old[op[0]], op[1]))
    return items


def _same(a: Any, b: Any) -> bool:  # noqa: ANN401 - any JSON value
    """Tell equal JSON apart from equal Python: True == 1, 1 == 1.0 key order is no matter there."""
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return list(a) == list(b) and all(_same(v, b[k]) for k, v in a.items())
    if isinstance(a, list):
        return len(a) == len(b) and all(map(_same, a, b, strict=True))
    return bool(a == b)


def _id(item: Any) -> object:  # noqa: ANN401 - any JSON value
    """Return what an item is found again by: a row's id, or the item itself when it is a plain value."""
    if isinstance(item, dict):
        return next(((k, item[k]) for k in IDS if isinstance(item.get(k), str | int)), None)
    return (type(item).__name__, item) if isinstance(item, str | int | float | bool) else None


def _ops(old: list[Any], new: list[Any]) -> list[list[Any]]:
    where: dict[object, int] = {}
    for was, item in enumerate(old):
        name = _id(item)
        if name is not None:
            where.setdefault(name, was)
    ops: list[list[Any]] = []
    for at, item in enumerate(new):
        name = _id(item)
        # A row with no name is compared to the one at its own place.
        i = where.get(name) if name is not None else (at if at < len(old) else None)
        patch = [REPLACE, item] if i is None else diff(old[i], item)
        if i is None or (patch is not None and patch[0] == REPLACE):
            ops.append([item])
        elif patch is not None:
            ops.append([i, patch])
        elif ops and len(ops[-1]) > 1 and isinstance(ops[-1][1], int) and sum(ops[-1]) == i:
            ops[-1][1] += 1
        else:
            ops.append([i, 1])
    return ops
