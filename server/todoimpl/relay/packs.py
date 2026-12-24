"""What a phone reads of a node: `pack/<name>`, the whole value, and `delta/<name>/r<rev>`, one rev's changes.

A phone that holds rev N reads the deltas after N, a few KB in place of 2.6 MB (kuhy, 2026-12-24: battery).
With none to start from, or after too long away, it reads the pack and the deltas after it. Each value has a
random `id` and a delta names the one it starts from (`was`): two PCs that write the same rev never leave a
phone with a mix.
DOCS-native-app-relay-publish.md.
"""

from __future__ import annotations

import base64
import json
import logging
import secrets
import zlib
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Final

from rtdb_relay.seal import pruned

from .treediff import apply, diff

if TYPE_CHECKING:
    from rtdb_relay.rtdb import Rtdb

log = logging.getLogger("todoimpl.relay")
SHARE: Final = 0.5  # a new pack once the deltas after the last one are over this much of it
LEAST: Final = 4096  # a pack counts as this big at least: a small node's deltas are never small beside it


def key(rev: int) -> str:
    """Return a delta's key: a letter first, or RTDB would answer with an array."""
    return f"r{rev:09d}"


def packed(value: object) -> str:
    """Return `value` as base64 of its deflated JSON."""
    raw = json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode()
    return base64.b64encode(zlib.compress(raw, 6)).decode()


def unpacked(z: str) -> Any:  # noqa: ANN401 - any JSON value
    """Return the value `packed` made `z` of."""
    return json.loads(zlib.decompress(base64.b64decode(z)))


def answer(result: dict[str, Any]) -> dict[str, Any]:
    """Return a read's `result` with `z`, its data packed, in place of `data` when that is shorter."""
    if "data" not in result:
        return result
    z = packed(result["data"])
    if len(z) >= len(json.dumps(result["data"], separators=(",", ":"), ensure_ascii=False)):
        return result
    return {**{k: v for k, v in result.items() if k != "data"}, "z": z}


@dataclass
class Packs:
    """One node's last written value and the deltas in the tree."""

    name: str
    value: Any = None
    id: str = ""  # of `value`; empty: nothing known, the next write is a pack
    size: int = 0  # of the pack
    at: int = 0  # the pack's rev
    sizes: dict[int, int] = field(default_factory=dict)  # each delta's, oldest first

    async def load(self, rtdb: Rtdb, rev: int) -> None:
        """Carry on from the tree: the last worker stopped at `rev`; what does not fit is packed anew."""
        pack = await rtdb.get(f"pack/{self.name}")
        deltas = await rtdb.get(f"delta/{self.name}")
        found = deltas if isinstance(deltas, dict) else {}
        rows = [(int(k[1:]), d) for k, d in sorted(found.items()) if isinstance(d, dict)]
        self.sizes = {step: len(d.get("z", "")) for step, d in rows}
        self.id = ""
        if not isinstance(pack, dict):
            return
        try:
            value, now, at = unpacked(pack["z"]), pack["id"], pack["rev"]
            for step in range(at + 1, rev + 1):
                delta = found[key(step)]
                if delta["was"] != now:
                    log.warning("relay: %s: rev %d starts from another value; packing anew", self.name, step)
                    return
                value, now = apply(value, unpacked(delta["z"])), delta["id"]
        except (KeyError, IndexError, TypeError, ValueError, AttributeError, zlib.error) as exc:
            log.warning("relay: %s: cannot carry on from the tree (%r); packing anew", self.name, exc)
            return
        if at <= rev:
            self.value, self.id, self.size, self.at = value, now, len(pack["z"]), at

    def step(self, value: object, rev: int) -> tuple[dict[str, Any], Packs] | None:
        """Return the PATCH that makes `value` this node's `rev` and the state after it; None: no change."""
        new = pruned(value)
        change = diff(self.value, new) if self.id else None
        if self.id and change is None:
            return None
        now, sizes = secrets.token_hex(8), dict(self.sizes)
        writes: dict[str, Any] = {}
        size, at = max(self.size, LEAST), self.at
        z = packed(change) if self.id else ""
        # A phone keeps what a wrong patch makes of its copy: one that does not give the value is never sent.
        if len(z) > size * SHARE or (z and json.dumps(apply(self.value, change)) != json.dumps(new)):
            z = ""
        if z:
            writes[f"delta/{self.name}/{key(rev)}"] = {"id": now, "was": self.id, "z": z}
            sizes[rev] = len(z)
        if not z or sum(n for r, n in sizes.items() if r > at) > size * SHARE:
            whole = packed(new)
            size, at = len(whole), rev
            writes[f"pack/{self.name}"] = {"rev": rev, "id": now, "z": whole}
        if not z:  # no phone gets over this rev by deltas
            old, sizes = sizes, {}
        else:
            old, total = {}, sum(sizes.values())
            for r in sorted(sizes):
                if r > at or total <= max(size, LEAST):
                    break
                old[r] = sizes.pop(r)
                total -= old[r]
        writes |= dict.fromkeys((f"delta/{self.name}/{key(r)}" for r in old), None)
        writes[f"rev/from/{self.name}"] = min(sizes, default=rev + 1)
        return writes, Packs(self.name, new, now, size, at, sizes)
