"""Writes what the Python version answers for real panels: the twin of test/panels_test.dart.

Run: TODOIMPL_ROOT=FOLDER PYTHONPATH=../../server ../../.venv/bin/python tool/write_panel_answers.py OUT NAME...
FOLDER/HOME/data/token-dashboard/tokens.sqlite is a copy of the store.
"""

import json
import sys
from contextlib import closing
from pathlib import Path

from todoimpl.tokens_api import db, router

QUERIES = ("", "scope=sub", "model=Opus&scope=main", "cwd=%2Fhome%2Fkuhy%2Fsrc%2Futils", "from=2026-12-01&to=2026-12-20")

out, *names = sys.argv[1:]
with closing(db.connect()) as conn:
    now = conn.execute("SELECT MAX(ts) FROM turns").fetchone()[0]
    found = [
        {"panel": name, "query": q, "out": router.PANELS[name].build(conn, db.parse_filters(conn, q, now))}
        for name in names
        for q in QUERIES
    ]
Path(out).write_text(json.dumps({"now": now, "store": db.store_path(), "found": found}), encoding="utf-8")
