"""The errors loop's test rig: one loop, its source files, and a gate the test can open and shut."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest
from errfakes import RunningScheduler, shim, write_kartka
from todoimpl.board.state import RunState, run_dir, save
from todoimpl.errors import ledger, onenote, route
from todoimpl.errors.gate import Gate
from todoimpl.errors.loop import ErrorLoop
from todoimpl.errors.marks import signatures
from todoimpl.errors.sources import Source
from todoimpl.repotask.ids import repo_card_id
from todoimpl.todo_mcp.client import TodoClient
from todoimpl.umbrella import note

if TYPE_CHECKING:
    from pathlib import Path

    from fake_todo_mcp import FakeTodoMcp
    from servicefakes import Rig

KEY = "kartka:02b0d43d9f"
CARD = repo_card_id("kuhyx/kartka")  # kartka's repo card: kuhy's own parts; tickets go on the automatic note


class StubGate(Gate):
    """The gate answers whatever the test says (`world.reason`)."""

    def __init__(self, world: World) -> None:
        super().__init__()
        self.world = world

    def check(self, root: Path, repo: str, now: float) -> str | None:
        return self.world.reason


class World:
    """One loop, its source files and a gate the test can open and shut."""

    def __init__(self, rig: Rig, fake: FakeTodoMcp, tmp: Path) -> None:
        self.rig, self.fake, self.tmp = rig, fake, tmp
        self.reason: str | None = "weekly"
        self.hook_log = tmp / "hook.log"
        self.state = tmp / "kartka-state.json"
        hook = shim(tmp / "run.sh", self.hook_log)
        build = shim(tmp / "build.sh", tmp / "build.log", out="88")
        self.source = Source(
            "kartka",
            "kuhyx/kartka",
            "kartka",
            self.state,
            (str(hook), "resolve", "{signature}"),
            (str(build),),
        )
        self.now = 1000.0
        self.made: list[str] = []  # the automatic notes the loop made (T2687)
        self.gate = StubGate(self)
        assert isinstance(rig.scheduler, RunningScheduler)
        self.sched: RunningScheduler = rig.scheduler
        self.loop = ErrorLoop(
            rig.root,
            cards=lambda: rig.backend.cache.snapshot().tasks,
            tasks=TodoClient(fake.url, fake.token),
            creator=rig.backend.new_task_service,  # type: ignore[arg-type]
            starter=rig.scheduler,
            gate=self.gate,
            sources=lambda: [self.source],
            clock=lambda: self.now,
            reds=onenote.Ports(create=self.create),
        )

    def create(self, text: str) -> str:
        """The todo CLI's stand-in: seed the automatic note the way the real app splits `# title` off."""
        head, _, body = text.partition("\n")
        self.made.append(self.fake.seed(None, head.removeprefix("# "), body))
        return self.made[-1]

    @property
    def card(self) -> str:
        """The automatic note's card id (T2687: every ticket is its child), kartka's card before there is one."""
        return f"{self.made[0][:8]}-0" if self.made else CARD

    def filed(self) -> list[str]:
        """The whole text of every child the automatic notes got, open or done (`onenote.full_text`)."""
        texts = []
        for made in self.made:
            body = (
                self.fake.store.notes[made].text.partition("\n\n")[2] if made in self.fake.store.notes else ""
            )
            for kid in note.children(body):
                keys = signatures(kid.text)
                label = onenote.Entry(kid.repo, tuple(keys), "").label if keys else kid.key
                texts.append(onenote.full_text(self.rig.root, label, kid.text))
        return texts

    def auto_text(self) -> str:
        """The automatic note's body ("" before there is one)."""
        return self.fake.store.notes[self.made[0]].text.partition("\n\n")[2] if self.made else ""

    def entries(self, *entries: dict[str, Any]) -> None:
        write_kartka(self.state, *entries)

    def tick(self) -> None:
        self.rig.backend.cache.refresh(fresh=True)  # the board's cache refreshes on its own thread
        self.loop.tick()

    def tools(self, name: str) -> list[dict[str, Any]]:
        return [args for tool, args in self.fake.calls if tool == name]

    def note_text(self) -> str:
        return "\n".join(n.text for n in self.fake.store.notes.values())

    def ledger(self) -> dict[str, dict[str, Any]]:
        return ledger.load(self.rig.root)

    def run(self, stage: str) -> None:
        save(run_dir(self.rig.root, self.card), RunState(task_id=self.card, stage=stage))

    def starts(self) -> list[tuple[Any, ...]]:
        return [c for c in self.sched.calls if c[0] == "start"]


def old_tick(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    """Tick as the loop did before T2687: a new ticket is a part of its repo's card, no fold moves it."""
    with monkeypatch.context() as m:
        m.setattr(route, "of_key", lambda _repo, _key: route.REPO)
        m.setattr(onenote, "fold", lambda *_a, **_k: 0)
        world.tick()
