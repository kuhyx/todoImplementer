"""Does a session's last reply hand kuhy work? Ported from ~/.claude/hooks/manual_steps_stop.py.

That Stop hook pushes the session to automate what it can. What is left, the board shows as Needs you.
One change: "Manual steps already minimal" ends a reply that lists his steps, so it counts here.
"""

from __future__ import annotations

import re

IC = re.IGNORECASE
M = re.IGNORECASE | re.MULTILINE
STEPS = 2  # this many step lines make a list of steps for him

HEADER = re.compile(
    r"\bwhat you (?:need|have) to do\b"
    r"|(?<![-\w])needs? you(?:r (?:login|password|phone|card|signature|approval|hands?|pin|2fa|code))?\b"
    r"(?! to (?:know|see|decide))"
    r"|\b(?:for you to do|left for you|on your side|your (?:turn|part|steps|actions))\b"
    r"|\byou(?:'ll| will)? (?:need|have) to (?!decide|choose|pick)"
    r"|\byou must\b"
    r"|\bonly you can (?:do|run|log|sign|approve|confirm|check|test|make|press|tap|click|enter|type)\b"
    r"|\bdo (?:it|this|that|these|them) (?:yourself|manually|by hand)\b"
    r"|\bmanual(?:ly)? (?:steps?|actions?|work)\b"
    r"|\bi can(?:'?t|not) [^.\n]{0,60}\bfor you\b"
    r"|\b(?:give|send|paste) me (?:your|the) [^.\n]{0,40}\b(?:token|key|password|login|code|file)\b"
    r"|\b(?:save|put|paste) it [^.\n]{0,50}\band (?:tell|send|give) me\b",
    IC,
)
TAG = re.compile(r"^[\s*_]*(?:A|Q|NEEDS ACTION)[*_]*:[*_]*[ \t]*(?P<body>[^\n]+)", M)  # an A: or Q: line
STEP = re.compile(
    r"^[ \t>]*(?:\d+[.)]|[-*•])[ \t]+(?:\*\*)?(?:please |then |next,? |first,? )?"
    r"(?:log ?in|sign ?in|sign|tap|click|press|open|go to|visit|download|upload|paste|copy|type|enter|"
    r"fill|scan|approve|confirm|plug|unplug|install|"
    r"run(?= [`'\"]| (?:in|this|these|that|the (?:command|script|line)))|"
    r"restart|reboot|send|call|email|print|pay|"
    r"register|create an? (?:account|token|key)|generate|choose|select|turn (?:on|off)|enable|disable|"
    r"tell|add|move|check)\b",
    M,
)
FENCE = re.compile(r"```.*?(?:```|\Z)", re.DOTALL)
QUOTE = re.compile(r"^[ \t]*>.*$", re.MULTILINE)
INLINE_QUOTE = re.compile(r"\"[^\"\n]{1,120}\"|“[^”\n]{1,120}”")  # quoted phrases are talked about
ALREADY = re.compile(r"manual steps already minimal", IC)


def _clean(reply: str) -> str:
    return INLINE_QUOTE.sub('""', QUOTE.sub("", FENCE.sub("", reply)))


def _line_at(text: str, pos: int) -> str:
    start = text.rfind("\n", 0, pos) + 1
    end = text.find("\n", pos)
    return text[start : end if end >= 0 else len(text)]


def lines(reply: str) -> list[str]:
    """Return the lines of `reply` that hand kuhy work or ask him something; empty when none do."""
    text = _clean(reply)
    if not text.strip():
        return []
    found = [_line_at(text, m.start()) for m in HEADER.finditer(text)]
    found += [m.group(0) for m in TAG.finditer(text)]
    steps = [_line_at(text, m.start()) for m in STEP.finditer(text)]
    if len(steps) >= STEPS or (steps and ALREADY.search(text)):
        found += steps
    if not found and ALREADY.search(text):
        found.append(_line_at(text, ALREADY.search(text).start()))  # type: ignore[union-attr]
    return list(dict.fromkeys(line.strip() for line in found if line.strip()))
