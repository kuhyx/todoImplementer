"""Does a session's last reply hand kuhy work? Ported from ~/.claude/hooks/manual_steps_stop.py.

That Stop hook pushes the session to automate what it can. What is left, the board shows as Needs you.
Changes: "Manual steps already minimal" ends a reply that lists his steps, so it counts here. So do "your only
step", "needs your tap" and "I can't do either from here" (6cf0c979-0, 2026-12-24); "nothing here needs you" does not.
"""

from __future__ import annotations

import re

IC = re.IGNORECASE
M = re.IGNORECASE | re.MULTILINE
STEPS = 2  # this many step lines make a list of steps for him
BLOCK = 8  # at most this many lines under a heading that hands him work

HEADER = re.compile(
    r"\bwhat you (?:need|have) to do\b"
    r"|(?<![-\w])needs? you(?:r (?:login|password|phone|card|signature|approval|hands?|pin|2fa|code))?\b"
    r"(?! to (?:know|see|decide))"
    r"|\b(?:for you to do|left for you|on your side|your (?:(?:only|one|last|next) )?(?:turn|part|steps?|actions?))\b"
    r"|\bneeds? [^.\n]{0,60}\byour (?:tap|yes|ok|approval|login|password|pin|code|answer|decision)\b"
    r"|\bwait(?:s|ing) (?:only )?(?:for|on) (?:you|your (?:tap|yes|ok|approval|login|password|pin|code|answer|decision))\b"
    r"|\bi can(?:'?t|not) (?![^.\n]{0,40}\bspeed)[^.\n]{0,40}\bfrom here\b"
    r"|\byou(?:'ll| will)? (?:need|have) to (?!decide|choose|pick)"
    r"|\byou must\b"
    r"|\bonly you can (?:do|run|log|sign|approve|confirm|check|test|make|press|tap|click|enter|type)\b"
    r"|\bdo (?:it|this|that|these|them) (?:yourself|manually|by hand)\b"
    r"|\bmanual(?:ly)? (?:steps?|actions?|work)\b"
    r"|\bi can(?:'?t|not) [^.\n]{0,60}\bfor you\b"
    r"|\b(?:give|send|paste) me (?:your|the) [^.\n]{0,40}\b(?:token|key|password|login|code|file)\b"
    r"|\b(?:save|put|paste) it [^.\n]{0,50}\band (?:tell|send|give) me\b"
    r"|\bplease (?:also |just |then |first |now )?(?:type|enter|unlock|tap|click|press|open|plug|unplug|try|tell|check|"
    r"confirm|approve|answer|choose|pick|log|sign|restart|reboot|connect|scan|send|paste|run|reply)\b"
    r"|\b(?:nothing|can(?:'?t|not))\b[^.\n]{0,60}\bwithout (?:your|his|kuhy's) "
    r"(?:tap|yes|ok|approval|login|password|pin|code|answer|decision)\b",
    IC,
)
# What stands before a heading that hands him nothing: "nothing here needs you", "that doesn't need you".
NOTHING = re.compile(
    r"\b(?:nothing|none|nobody|no one|no (?:more |manual )?(?:steps?|actions?|work))\b[^.,:;\n]{0,40}$|(?:n't|\bnot) $", IC
)
NONE = re.compile(r"[ \t*_]*:[ \t*_]*(?:none|nothing)\b", IC)  # "Steps left for you: none"
# A later reply takes back what an earlier one asked: "there's nothing you need to do", not "nothing else needs you".
OVER = re.compile(r"\b(?:nothing|no (?:steps?|actions?|work))\b(?! else| more| other)[^.,:;\n]{0,40}$", IC)
TAG = re.compile(r"^[\s*_]*(?:A|Q|NEEDS ACTION)[*_]*:[*_]*[ \t]*(?P<body>[^\n]+)", M)  # an A: or Q: line
STEP = re.compile(
    r"^[ \t>]*(?:\d+[.)]|[-*•])[ \t]+(?:\*\*)?(?:please |then |next,? |first,? )?"
    r"(?:log ?in|sign ?in|sign|tap|click|press|open|go to|visit|download|upload|paste|copy|type|enter|"
    r"fill|scan|approve|confirm|plug|unplug|unlock|install|"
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


def _blank(match: re.Match[str]) -> str:
    """Blank a match but keep its line breaks, so line numbers of the cleaned text match the reply's."""
    return "\n" * match.group(0).count("\n")


def _clean(reply: str) -> str:
    return INLINE_QUOTE.sub('""', QUOTE.sub("", FENCE.sub(_blank, reply)))


def _row(text: str, pos: int) -> int:
    return text.count("\n", 0, pos)


def _under(rows: list[str], row: int) -> list[int]:
    """Return the heading row and, when it ends in a colon, the rows under it up to a blank line."""
    if not rows[row].strip(" \t*_").endswith(":"):
        return [row]
    block = [row]
    for under in range(row + 1, min(row + 1 + BLOCK, len(rows))):
        if not rows[under].strip():
            break
        block.append(under)
    return block


def lines(reply: str) -> list[str]:
    """Return the lines of `reply` that hand kuhy work or ask him something; empty when none do.

    They are read in the cleaned text and returned as he wrote them, quotes kept. A heading such as
    "**Manual steps (only one):**" brings the lines under it, so the step itself shows.
    """
    text = _clean(reply)
    if not text.strip():
        return []
    rows = reply.split("\n")
    heads = [
        m.start()
        for m in HEADER.finditer(text)
        if not NOTHING.search(text, 0, m.start()) and not NONE.match(text, m.end())
    ]
    found = [row for at in heads for row in _under(rows, _row(text, at))]
    found += [_row(text, m.start("body")) for m in TAG.finditer(text)]
    steps = [_row(text, m.start()) for m in STEP.finditer(text)]
    already = ALREADY.search(text)
    if len(steps) >= STEPS or (steps and already):
        found += steps
    if not found and already:
        found.append(_row(text, already.start()))
    return [rows[row].strip() for row in dict.fromkeys(found) if rows[row].strip()]


def of(replies: list[str]) -> list[str]:
    """Return what the newest of `replies` (`lastturn.said`) that asks kuhy for something asks him.

    One that says he has nothing to do ends the search: it takes back what an older one asked.
    """
    for reply in replies:
        if found := lines(reply):
            return found
        text = _clean(reply)
        if any(NONE.match(text, m.end()) or OVER.search(text, 0, m.start()) for m in HEADER.finditer(text)):
            return []
    return []
