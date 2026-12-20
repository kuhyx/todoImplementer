"""A card's terminal session on the free API credits: a small REPL on the Claude Agent SDK in `ti-<card>`.

kuhy (2026-12-20): the board's cards did not touch the credits since every card became a `claude` in tmux, even
while the daily allowance held the plan ("I basically want both of those worlds"). The credits pay only for the
Agent SDK, never for the `claude` CLI (DOCS-credits.md), so while `credits.route.choose` says credits the drive
starts this REPL in the card's tmux session instead of his `claude` wrapper (`term/driver.py`; started by
`creditline.line`, in the SDK's venv). The SDK's CLI loads his user, project and local settings (hooks, model
rules, permissions) and writes the same transcript, so `claude --resume <id>` continues it on the plan.

Attach and type as in Claude Code: Enter sends, a paste is one message, Escape stops the turn, `/model <id>`
switches the model, `/effort <level>` the reasoning effort (the SDK has no setter: the client reconnects on the
session), `/plan` hands the session to his `claude` on the plan, `/exit` ends it. A message typed mid-turn waits
for the turn's end. Every turn writes a ledger line (route `credits`) and its live cost to
`<root>/credit-live/<card>.json`, so the weekly pace counts it. When the pace says no (cap, credits off or
exhausted, no key) before a turn, or the spend reaches the cap mid-turn (the turn is interrupted), the session
execs `claude --resume <id>` with the waiting message, or a continue note: the same session goes on on the plan.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import importlib
import os
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from todoimpl.apikey.store import read_key
from todoimpl.credits import errors, ledger, live, marks, pacing, route, setting

from .creditio import PASTE_OFF, PASTE_ON, RESULT_CHARS, Keys, Meter, result_line, tool_line
from .creditline import MODULE, line, may_start, plan_argv  # noqa: F401 - their old home

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

MAX_LINE = 256 * 1024 * 1024  # one big tool result must not fail the turn (T2271)
CONTINUE = "The free API credits reached this week's cap mid-turn: you now run on the Max plan. Carry on."
EXHAUSTED_HOURS = 3600.0
HANDOFF_DIR = "handoff"  # <run dir>/handoff: the context gate's handoffs of a credit session (CC_CONTINUE_HANDOFF_DIR)


class Repl:
    """One credit session: read his messages, run them as turns, print what Claude does."""

    def __init__(self, ns: argparse.Namespace, write: Callable[[str], None]) -> None:  # noqa: D107
        self.ns, self.write = ns, write
        self.root, self.card = Path(ns.root), ns.card
        self.model = ns.pin or setting.model()
        self.effort: str | None = getattr(ns, "effort", None)  # None: his settings decide, as in `claude`
        self.reopen = False  # `/effort`: the SDK has no setter, so the client reconnects on the session
        self.session: str | None = ns.resume
        self.queue: asyncio.Queue[str] = asyncio.Queue()
        self.keys, self.typed = Keys(), ""
        self.client: Any = None
        self.running = False
        self.total = 0.0  # the CLI's cumulative cost in this process, to price each turn
        self.handoff: list[str] | None = None
        self.taken: set[str] = set()  # handoffs already continued from

    def first_prompt(self) -> str | None:  # noqa: D102
        if self.ns.text is not None:
            return str(self.ns.text)
        if self.ns.prompt_file:
            return Path(self.ns.prompt_file).read_text(encoding="utf-8")
        return None

    def system_prompt(self) -> dict[str, str]:
        """Claude Code's prompt plus the board's lines for the card (`--system-file`, as `claude_line`)."""
        out = {"type": "preset", "preset": "claude_code"}
        path = Path(self.ns.system_file) if getattr(self.ns, "system_file", None) else None
        if path is not None and path.is_file():
            out["append"] = path.read_text(encoding="utf-8")
        return out

    def on_input(self, data: str) -> None:
        """Fold typed bytes into the line being edited; Enter queues it, Escape stops the turn."""
        for kind, value in self.keys.feed(data):
            if kind in {"text", "paste"}:
                self.typed += value
                self.write(value)
            elif kind == "back" and self.typed:
                self.typed = self.typed[:-1]
                self.write("\b \b")
            elif kind == "enter" and self.typed.strip():
                self.write("\n")
                self.queue.put_nowait(self.typed)
                self.typed = ""
            elif kind == "esc" and self.running and self.client is not None:
                self.write("\n[interrupted]\n")
                asyncio.get_running_loop().create_task(self.client.interrupt())

    def hand_to_plan(self, why: str, text: str | None) -> None:
        """Leave the credits: the session goes on in his `claude` on the plan (exec'd after the loop ends)."""
        self.write(f"\n[{why}: handing this session to claude on the plan]\n")
        prompt = None if self.session else (Path(self.ns.prompt_file) if self.ns.prompt_file else None)
        system = Path(self.ns.system_file) if getattr(self.ns, "system_file", None) else None
        self.handoff = plan_argv(resume=self.session, text=text, prompt_file=prompt, pin=self.ns.pin,
                                 effort=self.effort, system=system)  # fmt: skip

    async def turn(self, prompt: str) -> bool:
        """Run one message as a turn; False when the session moves to the plan."""
        if prompt.strip() == "/plan":
            self.hand_to_plan("/plan", None)
            return False
        if prompt.strip().startswith("/model "):
            self.model = prompt.strip().split(maxsplit=1)[1]
            await self.client.set_model(self.model)
            self.write(f"[model: {self.model}]\n")
            return True
        if prompt.strip().startswith("/effort "):
            self.effort = prompt.strip().split(maxsplit=1)[1]
            self.reopen = True
            self.write(f"[effort: {self.effort}]\n")
            return True
        if (why := may_start(self.root, time.time())) is not None:
            self.hand_to_plan(why, prompt)
            return False
        meter, capped = Meter(self.model), False
        self.running = True
        live.mark(self.root, self.card, 0.0)
        try:
            await self.client.query(prompt)
            async for msg in self.client.receive_response():
                kind = type(msg).__name__
                if kind == "AssistantMessage":
                    self.show(msg.content)
                    live.mark(self.root, self.card, meter.add(msg.message_id, msg.model, msg.usage))
                    if not capped and pacing.pace(self.root, time.time()).hard_stop:
                        capped = True
                        self.write("\n[free API credits at this week's cap: stopping the turn]\n")
                        await self.client.interrupt()
                elif kind == "UserMessage" and isinstance(msg.content, list):
                    self.show(msg.content)
                elif kind == "ResultMessage":
                    self.session = msg.session_id or self.session
                    self.record(msg, meter)
                    if msg.is_error and self.failed(str(msg.result or msg.errors or "")):
                        self.hand_to_plan("free API credits refused the turn", prompt)
                        return False
        finally:
            self.running = False
            live.unmark(self.root, self.card)
        if capped:
            self.hand_to_plan("free API credits at this week's cap", CONTINUE)
            return False
        return True

    def show(self, blocks: list[Any]) -> None:
        """Print the text, tool calls and tool results of one message."""
        for block in blocks:
            kind = type(block).__name__
            if kind == "TextBlock" and block.text.strip():
                self.write(f"\n{block.text.rstrip()}\n")
            elif kind == "ToolUseBlock":
                self.write(tool_line(block.name, block.input if isinstance(block.input, dict) else {}) + "\n")
            elif kind == "ToolResultBlock":
                self.write(result_line(block.content) + "\n")

    def record(self, msg: Any, meter: Meter) -> None:  # noqa: ANN401 - the SDK's ResultMessage
        """Write the turn's ledger line: the CLI's cumulative cost minus the last turn's, else the estimate."""
        cost = meter.total
        total = msg.total_cost_usd
        if isinstance(total, int | float) and total > 0:
            cost = total - self.total if total >= self.total else total
            self.total = float(total)
        now = time.time()
        ledger.record(
            self.root, task=self.card, stem=f"term-{self.card}-{now:.3f}", role="term", route=route.CREDITS,
            session_id=self.session, cumulative=None, ended_at=now, estimate=max(cost, 0.0),
        )  # fmt: skip
        pace = pacing.pace(self.root, now)
        self.write(f"\n[free credits: this turn ≈${cost:.2f}, period ≈${pace.spent_usd:.2f} of ${pace.cap_usd:.0f}]\n> ")

    def failed(self, text: str) -> bool:
        """Mark the credits off or exhausted when the API says they cannot pay; True then."""
        now = time.time()
        if errors.balance_low(text):
            setting.turn_off(errors.BALANCE_REASON, now)
            return True
        if errors.exhausted(text):
            marks.mark_exhausted(self.root, now + EXHAUSTED_HOURS, text)
            return True
        return False

    def handoff_file(self) -> Path | None:
        """The context gate's unread handoff of this session (kuhy, 2026-12-20: at the cap it opened `claude` on
        the plan in tmux; `CC_CONTINUE_HANDOFF_DIR` makes it only write the file, continued here on the credits)."""
        if not self.session:
            return None
        path = Path(self.ns.run_dir) / HANDOFF_DIR / f"auto-{self.session}.md"
        return path if path.is_file() and str(path) not in self.taken else None

    def options(self, sdk: Any, key: str) -> Any:  # noqa: ANN401 - the SDK's ClaudeAgentOptions
        """Return the SDK options for one client: the card's session, on his settings, paid by the key."""
        env = {"ANTHROPIC_API_KEY": key, "CC_CONTINUE_HANDOFF_DIR": str(Path(self.ns.run_dir) / HANDOFF_DIR)}
        return sdk.ClaudeAgentOptions(
            cwd=str(Path.cwd()), model=self.model, resume=self.session, effort=self.effort,
            setting_sources=["user", "project", "local"],
            system_prompt=self.system_prompt(),
            tools={"type": "preset", "preset": "claude_code"},
            env=env, max_buffer_size=MAX_LINE,
        )  # fmt: skip

    async def run(self) -> None:
        """Connect, run the first prompt (if any), then each message he sends, until /exit or a handoff."""
        sdk = importlib.import_module("claude_agent_sdk")
        key = read_key()
        if key is None:
            self.hand_to_plan("no usable API key", self.ns.text)
            return
        self.write(f"Free API credits session ({self.model}). Esc stops a turn, /plan moves to the plan.\n")
        first = self.first_prompt()
        while True:  # a new client after `/effort` (same session) or at the context cap (a fresh one)
            first = await self.session_loop(sdk, key, first)
            if first is None:
                return

    async def session_loop(self, sdk: Any, key: str, first: str | None) -> str | None:  # noqa: ANN401
        """Run one client until /exit or the plan (None), `/effort` ("": reconnect) or the cap (the next prompt)."""
        self.reopen = False
        async with sdk.ClaudeSDKClient(options=self.options(sdk, key)) as client:
            self.client = client
            pending = first or None
            if pending is None:
                self.write("> ")
            while True:
                if pending is None:
                    pending = await self.queue.get()
                    if pending.strip() == "/exit":
                        return None
                else:
                    self.write(f"> {pending.splitlines()[0][:RESULT_CHARS] if pending.strip() else ''}\n")
                if not await self.turn(pending):
                    return None
                pending = None
                if (handoff := self.handoff_file()) is not None:
                    self.taken.add(str(handoff))
                    self.write(f"\n[context cap: continuing on the free credits in a new session from {handoff}]\n")
                    self.session = None
                    return f"Implement {handoff}"
                if self.reopen:
                    return ""


def parse(argv: Sequence[str]) -> argparse.Namespace:  # noqa: D103
    p = argparse.ArgumentParser(prog=MODULE)
    for name in ("--root", "--card", "--run-dir"):
        p.add_argument(name, required=True)
    for name in ("--pin", "--effort", "--resume", "--text", "--prompt-file", "--system-file"):
        p.add_argument(name)
    return p.parse_args(list(argv))


def main(argv: Sequence[str] | None = None) -> int:
    """Run the REPL on the tty; when it hands off, exec his `claude` on the plan in its place."""
    ns = parse(sys.argv[1:] if argv is None else argv)

    def write(text: str) -> None:
        sys.stdout.write(text.replace("\n", "\r\n") if tty else text)
        sys.stdout.flush()

    fd, tty = sys.stdin.fileno(), sys.stdin.isatty()
    saved = None
    if tty:
        import termios  # noqa: PLC0415 - POSIX only, the REPL runs in tmux
        import tty as ttymod  # noqa: PLC0415

        saved = termios.tcgetattr(fd)
        ttymod.setcbreak(fd)
        write(PASTE_ON)
    repl = Repl(ns, write)

    async def go() -> None:
        loop = asyncio.get_running_loop()

        def readable() -> None:
            data = os.read(fd, 65536)
            if not data:  # the terminal went away: end the session after the turn
                loop.remove_reader(fd)
                repl.queue.put_nowait("/exit")
                return
            repl.on_input(data.decode("utf-8", "replace"))

        loop.add_reader(fd, readable)
        await repl.run()

    try:
        asyncio.run(go())
    except KeyboardInterrupt:
        pass
    finally:
        live.unmark(repl.root, repl.card)
        if saved is not None:
            import termios  # noqa: PLC0415

            write(PASTE_OFF)
            termios.tcsetattr(fd, termios.TCSADRAIN, saved)
    if repl.handoff is not None:
        with contextlib.suppress(OSError):
            os.execvp(repl.handoff[0], repl.handoff)  # noqa: S606 - his own `claude`, as host.start runs it
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
