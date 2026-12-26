"""Print what the parts of a big `flutter test` say as one run, and find its exit code.

Standard library only, like flutter_parts.py, which loads it.
"""

from __future__ import annotations

import re

NO_TESTS = 79  # package:test's exit code when a filter matches nothing
END = re.compile(
    r"^(?:\d+:\d\d )?(?:\+(\d+))?(?: ~(\d+))?(?: -(\d+))?: "  # (the failures-only reporter shows no time)
    r"(?:All (?:other )?tests passed!|Some tests failed\.|All tests skipped\.|No tests ran\.)\s*$"
)


def report(texts: list[str], codes: list[int], parts: int) -> int:
    """Print each part's output and one closing line for all; return the exit code for all."""
    passed = skipped = failed = 0
    for text in texts:
        kept = []
        for line in text.splitlines():
            if end := END.match(line):
                counts = [int(n or 0) for n in end.groups()]
                passed, skipped, failed = passed + counts[0], skipped + counts[1], failed + counts[2]
            else:
                kept.append(line)
        if kept:
            print("\n".join(kept))
    ran = [c for c in codes if c != NO_TESTS]
    code = next((c for c in ran if c), 0) if ran else NO_TESTS
    verdict = "All tests passed!" if not code else "Some tests failed." if ran else "No tests ran."
    counts_ = f"+{passed}" + (f" ~{skipped}" if skipped else "") + (f" -{failed}" if failed else "")
    print(f"{counts_}: {verdict} ({parts} parts side by side)", flush=True)
    return code
