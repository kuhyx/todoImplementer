"""Which tables of two token stores differ: ``compare.py ONE OTHER``; 1 when one does."""

import sqlite3
import sys

one, other = (sqlite3.connect(path) for path in sys.argv[1:3])
differs = False
for (table,) in one.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY 1"):
    # The time of the pass itself.
    query = f"SELECT * FROM {table}" + (" WHERE key != 'refreshed_at'" if table == "meta" else "")
    left, right = (sorted(map(repr, store.execute(query))) for store in (one, other))
    same = left == right
    differs |= not same
    print(f"{table}: {len(left)} {len(right)} {'same' if same else 'DIFFERENT'}")
    if not same:
        for row in [*sorted(set(left) - set(right))[:1], *sorted(set(right) - set(left))[:1]]:
            print("   ", row[:260])
sys.exit(differs)
