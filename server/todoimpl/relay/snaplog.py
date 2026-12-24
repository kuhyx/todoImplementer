"""The log of a published node: what each new version changed, and now and then the whole (`log/<name>`).

    log/<name>/full        {rev, n, j|z}   the whole value at `rev`
    log/<name>/d/r<rev>    {rev, n, j|z}   the operation (`difflog.py`) that makes `rev` from the version before it
                           {rev, n, f: 1}  no operation: read the full one

A phone that holds version `rev` reads the entries from its own on and applies the later ones; its own must still
be there with the same nonce `n`, so a log that began anew under old numbers is never taken for its own. The whole
value is written again once the entries since are worth half of it; the ones older than the last whole one leave.
`snap/<name>` stays for the apps that do not know the log.
"""

from __future__ import annotations

import secrets
from typing import Any, Final

from rtdb_relay.seal import pruned

from . import difflog

NAMES: Final = ("board", "sessions", "usage")  # the merges are small and seldom change
KEY: Final = "r{:012d}"  # RTDB sorts and returns number-like keys as numbers, or the node as a list


class SnapLog:
    """Makes the writes of one node's log; `write` is the PATCH body of `log/<name>`."""

    def __init__(self, old: list[str] | None = None) -> None:
        """Begin a new log over the entry keys `old`, which the first write removes."""
        self._keys = list(old or ())
        self._held: Any = None
        self._whole = 0  # characters of the last whole value; 0: the next write begins the log anew
        self._since = 0  # characters of the entries after it
        self._full_key = ""
        self._gone: list[str] = []  # what the last write removes, if it arrives

    def restart(self) -> None:
        """Begin anew with the next write: the last one failed, or nobody knows whether it did."""
        self._whole = 0
        self._keys = self._gone + self._keys

    def _step(self, value: object) -> dict[str, str] | None:
        """Return the packed operation from the held value to `value`, None when only the whole one will do."""
        if not self._whole:
            return None
        op = difflog.diff(self._held, value) or ({"o": {}} if isinstance(value, dict) else {"v": value})
        # `True == 1` and an object's order: equal is not enough, the phone must hold the same bytes.
        if difflog.dumps(difflog.apply(op, self._held)) != difflog.dumps(value):
            return None
        step = difflog.pack(op)
        return step if _size(step) < self._whole else None

    def write(self, rev: int, node: object) -> dict[str, Any]:
        """Return what version `rev` = `node` writes, and hold it."""
        value = pruned(node)  # what `snap/<name>` gives back
        head = {"rev": rev, "n": secrets.token_hex(4)}
        step = self._step(value)
        key = KEY.format(rev)
        body: dict[str, Any] = {f"d/{key}": {**head, **(step or {"f": 1})}}
        size = _size(step) if step else 0
        self._since += size
        gone: list[str] = []
        if step is None or self._since * 2 > self._whole or size * 3 > self._whole:
            whole = difflog.pack(value)
            body["full"] = {**head, **whole}
            # A phone may have just read the whole value before this one: its entries stay until the next.
            first = self._full_key if step else key
            gone = [k for k in self._keys if k < first or step is None]
            self._whole, self._since, self._full_key = _size(whole), 0, key
        body |= {f"d/{k}": None for k in gone if k != key}
        self._keys = [k for k in self._keys if k not in gone and k != key] + [key]
        self._held, self._gone = value, gone
        return body


def _size(packed: dict[str, str]) -> int:
    return sum(map(len, packed.values()))
