"""What the board measured of each held build outlives a restart of the board (1ce63233).

A deploy restarts the board many times a day, and a restart threw the `contention.Meter` of each held build away: all
the time before it counted as the build's own. From 24 to 29 Dec 2026 that filed 67 builds as slow against their
repo that nobody had measured, the last a scratch APK of 43 to 46 s that took 60 s beside other work. The hold ceiling
writes the meters down after each look, as nobody tells the board that it is about to end, and a new one goes on with
them. Only the restart itself is a gap then, and `Meter.look` judges it as any other gap.
"""

from __future__ import annotations

import json
from dataclasses import asdict, fields
from pathlib import Path
from typing import Any

from todoimpl import atomic
from todoimpl.runner.files import read_json

from .buildticket import Ticket
from .contention import Meter, Waits

FILE = "held-meters.json"  # under the build root
PLAIN = tuple(f.name for f in fields(Meter) if f.name not in {"quota", "seen", "counters", "held", "busy"})


def _put(meter: Meter) -> dict[str, Any]:
    """Return the meter as JSON can hold it: no paths, and a list of pairs for each table."""
    last = meter.counters
    return {
        **{name: getattr(meter, name) for name in PLAIN},
        "quota": meter.quota,
        "seen": list(meter.seen.items()),
        "counters": None if last is None else {**last._asdict(), "group": str(last.group)},
        "held": [(str(scope), s) for scope, s in meter.held.items()],
        "busy": list(meter.busy.items()),
    }


def _get(data: dict[str, Any]) -> Meter:
    last, quota = data["counters"], data["quota"]
    return Meter(
        **{name: data[name] for name in PLAIN},
        quota=None if quota is None else (quota[0], quota[1]),
        seen={n: (ran, stood) for n, (ran, stood) in data["seen"]},
        counters=None if last is None else Waits(**{**last, "group": Path(last["group"])}),
        held={Path(scope): s for scope, s in data["held"]},
        busy=dict(data["busy"]),
    )


def save(base: Path, builds: list[tuple[Ticket, Meter, dict[str, Any]]]) -> None:
    """Write down each held build: its ticket, its meter, and what else the hold ceiling knows of it."""
    data = [{"ticket": asdict(t), "meter": _put(m), "more": more} for t, m, more in builds]
    atomic.write_text(base / FILE, json.dumps(data), durable=False)  # each 2 s, and a lost one costs little


def load(base: Path) -> list[tuple[Ticket, Meter, dict[str, Any]]]:
    """Return the builds of the last `save`; one that does not read (an older board wrote it) is left out."""
    data = read_json(base / FILE)
    found = []
    for one in data if isinstance(data, list) else []:
        try:
            found.append((Ticket(**one["ticket"]), _get(one["meter"]), dict(one["more"])))
        except (KeyError, TypeError, ValueError, IndexError):  # fmt: skip
            continue
    return found
