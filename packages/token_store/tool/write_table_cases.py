"""Writes test/fixtures/table_cases.json: what the Python table layer answers.

Run: PYTHONPATH=../../server ../../.venv/bin/python tool/write_table_cases.py
"""

import hashlib
import json
from pathlib import Path

from todoimpl.tokens_api import tables

ROWS = [
    {"name": "Zoë", "usd": 2.5, "n": 3, "ok": True, "tag": "done", "in": [{"a": 1}, {"a": 2}]},
    {"name": "adam", "usd": None, "n": 1, "ok": False, "tag": "done", "in": []},
    {"name": "Ola|x", "usd": 0.5, "n": 3, "ok": True, "tag": "open", "in": [{"a": 2}]},
    {"name": "ola", "usd": 10, "n": 2, "ok": None, "tag": "open", "more": {"b": 1}},
    {"name": None, "usd": -1.0, "n": "7", "ok": True, "tag": "x" * 41},
]
PAYLOAD = {"total": 3, "rows": ROWS, "empty": [], "plain": [1, 2], "deep": {"rows": ROWS[:2], "one": None}}
QUERIES = [
    "", "t.rows.q=OLA", "t.rows.q=zo%C3%AB", "t.rows.q=2.5", "t.rows.q=true", "t.rows.sort=usd",
    "t.rows.sort=-usd", "t.rows.sort=-n,name", "t.rows.sort=ok,-name", "t.rows.sort=--n,-,", "t.rows.limit=2",
    "t.rows.limit=0", "t.rows.limit=-1", "t.rows.limit=x", "t.rows.limit=", "t.rows.f.usd=0..3", "t.rows.f.usd=1..",
    "t.rows.f.usd=..1", "t.rows.f.usd=2.5", "t.rows.f.ok=0..1", "t.rows.f.name=~ol", "t.rows.f.name=%3Dola|adam",
    "t.rows.f.name==ola", "t.rows.f.ok==true", "t.rows.f.usd==", "t.rows.f.none=~a", "t.rows.f.name=",
    "t.deep.rows.sort=name&t.rows.in.limit=1", "t.rows.in.f.a=2..", "a=b&&t.rows.q=a+b&t.rows.q=x", "t.rows.q=%zz%4",
    "t.more.q=1&t.rows.limit=3&t.rows.sort=-tag",
]
DEFAULTS = {"rows": {"limit": "2", "sort": "name"}}



def answer(query: str, defaults: dict[str, dict[str, str]] | None) -> str:
    """Return the answer as text, so that the order of the keys counts too."""
    return json.dumps(tables.apply(PAYLOAD, query, defaults))


cases = [
    {"query": q, "defaults": d, "sha256": hashlib.sha256(answer(q, d).encode()).hexdigest()}
    for q in QUERIES
    for d in (None, DEFAULTS)
]
out = Path(__file__).parent.parent / "test/fixtures/table_cases.json"
found = {"payload": PAYLOAD, "first": json.loads(answer("", None)), "cases": cases}
out.write_text(json.dumps(found, indent=1) + "\n", encoding="utf-8")
