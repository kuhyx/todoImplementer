"""Gate: no repo file, path or commit message contains a value from the private denylist.

The denylist lives outside the repo (default ~/.config/todoImplementer/private-denylist.txt, override with
TODOIMPL_PRIVATE_DENYLIST). A line is a literal substring, or "re:<regex>"; "#" starts a comment. Matching is
case-insensitive. A missing or empty denylist fails closed: an unchecked repo is not a clean repo.

A file whose content was clean is not searched again (that took 9 s of a commit's 10 on a small laptop): the
hashes are in the git folder; a changed denylist or script starts them over. Paths and messages are always
searched.

Usage: check_private.py [--root DIR] [--message TEXT | --message-file FILE]
"""

import argparse
import hashlib
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from repo_files import repo_files

ENV_VAR = "TODOIMPL_PRIVATE_DENYLIST"
DEFAULT_PATH = Path("~/.config/todoImplementer/private-denylist.txt")


@dataclass(frozen=True)
class Hit:
    """One denylisted value found at a place (a file path, "path:line" or the commit message)."""

    where: str
    pattern: str


def denylist_path() -> Path:
    """Return the denylist file: the env override, else the default under HOME."""
    return Path(os.environ.get(ENV_VAR) or DEFAULT_PATH).expanduser()


def load_patterns(path: Path) -> list[re.Pattern[str]]:
    """Compile the denylist; raise ValueError when it is missing or holds no pattern."""
    if not path.is_file():
        msg = f"denylist not found at {path}"
        raise ValueError(msg)
    patterns: list[re.Pattern[str]] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        source = line[3:] if line.startswith("re:") else re.escape(line)
        patterns.append(re.compile(source, re.IGNORECASE))
    if not patterns:
        msg = f"denylist at {path} is empty"
        raise ValueError(msg)
    return patterns


def scan_text(where: str, text: str, patterns: list[re.Pattern[str]]) -> list[Hit]:
    """Return a Hit per (line, pattern) match; `where` names the file ("path:line") or message."""
    hits: list[Hit] = []
    for number, line in enumerate(text.splitlines(), start=1):
        hits.extend(Hit(f"{where}:{number}", p.pattern) for p in patterns if p.search(line))
    return hits


class CleanFiles:
    """The hashes of file contents that held no denylisted value, kept between runs."""

    def __init__(self, root: Path) -> None:
        """Load the hashes found with this script and denylist: the file name says which, so no others mix in."""
        git_dir = subprocess.run(  # noqa: S603 - fixed argv, no shell
            ["git", "-C", str(root), "rev-parse", "--path-format=absolute", "--git-common-dir"],  # noqa: S607
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        rules = hashlib.sha256(Path(__file__).read_bytes() + b"\0" + denylist_path().read_bytes()).hexdigest()
        self.file = Path(git_dir) / f"private-clean-{rules}.txt"
        for old in self.file.parent.glob("private-clean-*.txt"):
            if old != self.file:
                old.unlink(missing_ok=True)
        self.hashes = set(self.file.read_text(encoding="ascii").split()) if self.file.is_file() else set()

    def add(self, digest: str) -> None:
        """Store one clean content at once, so a run stopped by a time limit still gets further each time."""
        self.hashes.add(digest)
        with self.file.open("a", encoding="ascii") as out:
            out.write(f"{digest}\n")


def scan_repo(root: Path, patterns: list[re.Pattern[str]]) -> list[Hit]:
    """Scan every repo file's path and text content."""
    hits: list[Hit] = []
    clean = CleanFiles(root)
    for rel in repo_files(root):
        hits.extend(Hit(str(rel), p.pattern) for p in patterns if p.search(str(rel)))
        data = (root / rel).read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if b"\0" in data or digest in clean.hashes:
            continue
        found = scan_text(str(rel), data.decode("utf-8", errors="replace"), patterns)
        hits.extend(found)
        if not found:
            clean.add(digest)
    return hits


def main(argv: list[str]) -> int:
    """Exit 0 clean, 1 on a hit, 2 when the denylist cannot be used."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--message")
    parser.add_argument("--message-file", type=Path)
    args = parser.parse_args(argv)
    try:
        patterns = load_patterns(denylist_path())
    except ValueError as error:
        print(f"check_private: {error}", file=sys.stderr)
        return 2
    hits = scan_repo(args.root, patterns)
    message = args.message
    if args.message_file:
        message = args.message_file.read_text(encoding="utf-8")
    if message:
        hits += scan_text("commit-message", message, patterns)
    for hit in hits:
        print(f"private value at {hit.where} (pattern {hit.pattern})")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
