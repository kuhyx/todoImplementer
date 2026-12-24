"""Add up the lcov files of a coverage run that flutter_parts.py ran in parts (f30d34f9). Standard library only."""

from __future__ import annotations

from pathlib import Path


def asked(rest: list[str]) -> Path:
    """Return the file a coverage run with the options `rest` writes."""
    path = "coverage/lcov.info"
    for word, value in zip(rest, [*rest[1:], ""], strict=True):
        if word == "--coverage-path":
            path = value
        elif word.startswith("--coverage-path="):
            path = word.partition("=")[2]
    return Path(path)


def add_up(parts: list[Path], to: Path) -> None:
    """Write the lcov file of the whole run: every line of the parts' files, its hits added up."""
    hits: dict[str, dict[int, int]] = {}
    for part in parts:
        lines: dict[int, int] = {}
        for record in part.read_text(encoding="utf-8").splitlines():
            kind, _, value = record.partition(":")
            if kind == "SF":
                lines = hits.setdefault(value, {})
            elif kind == "DA":
                line, count = value.split(",")[:2]
                lines[int(line)] = lines.get(int(line), 0) + int(count)
    out: list[str] = []
    for source, lines in hits.items():
        out += [f"SF:{source}", *(f"DA:{line},{count}" for line, count in sorted(lines.items()))]
        out += [f"LF:{len(lines)}", f"LH:{sum(1 for count in lines.values() if count)}", "end_of_record"]
    to.parent.mkdir(parents=True, exist_ok=True)
    to.write_text("\n".join([*out, ""]), encoding="utf-8")
