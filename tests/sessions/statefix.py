"""A transcript with a background job, a systemd unit, a push and three kinds of tool error, shaped like the real records."""

from __future__ import annotations

import sessfix as fx
from sessrunner import FakeRunner, ok
from todoimpl.sessions.commands import CommandResult

SHORT = "abc1234"
FULL = "abc1234" + "0" * 33
REPO = "kuhyx/demo"
UNIT = "claude-job-1.service"
PUSH_OUT = f"To github.com:{REPO}.git\n   9999999..{SHORT}  main -> main\n"


def use(ident: str, command: str, ts: str, **extra: object) -> fx.Record:
    """An assistant record carrying one Bash tool_use."""
    record = fx.assistant(None, ts)
    record["message"]["content"] = [
        {"type": "tool_use", "id": ident, "name": "Bash", "input": {"command": command, **extra}}
    ]
    return record


def result(
    ident: str, text: str, ts: str, *, error: bool = False, detail: object = None, **extra: object
) -> fx.Record:
    """A user record carrying one tool_result (and the `toolUseResult` detail Claude Code adds)."""
    block = {"type": "tool_result", "tool_use_id": ident, "content": text, "is_error": error}
    record = fx.user([block], ts, **extra)
    if detail is not None:
        record["toolUseResult"] = detail
    return record


def records(*, notified: bool = False, retried: bool = False) -> list[fx.Record]:
    """The whole session: prompt, job, unit, push, billing / permission / archived errors, a tagged ending."""
    out = [
        fx.user("run the checks", "2026-12-01T08:00:00.000Z"),
        use("toolu_job", "make test > /tmp/out.log", "2026-12-01T08:00:01.000Z", run_in_background=True),
        result(
            "toolu_job",
            "started",
            "2026-12-01T08:00:02.000Z",
            detail={"backgroundTaskId": "bjob1", "backgroundOutputPath": "/tmp/jobs/bjob1.output"},
        ),
        use("toolu_unit", "systemd-run --user --unit=claude-job-1 sleep 900", "2026-12-01T08:00:03.000Z"),
        result("toolu_unit", f"Running as unit: {UNIT}; invocation ID: 1234", "2026-12-01T08:00:04.000Z"),
        use("toolu_push", "git push origin main", "2026-12-01T08:00:05.000Z"),
        result("toolu_push", PUSH_OUT, "2026-12-01T08:00:06.000Z"),
        use("toolu_bill", "claude -p hi", "2026-12-01T08:00:07.000Z"),
        result(
            "toolu_bill", "Exit code 1\nCredit balance is too low", "2026-12-01T08:00:08.000Z", error=True
        ),
        use("toolu_deny", "rm -rf /tmp/x", "2026-12-01T08:00:09.000Z"),
        result(
            "toolu_deny",
            "Permission to use Bash with command rm -rf /tmp/x has been denied.",
            "2026-12-01T08:00:10.000Z",
            error=True,
            toolDenialKind="permission-rule",
        ),
        use("toolu_arch", "git push origin side", "2026-12-01T08:00:11.000Z"),
        result(
            "toolu_arch",
            "remote: This repository was archived so it is read-only.\nfatal: unable",
            "2026-12-01T08:00:12.000Z",
            error=True,
        ),
        use("toolu_other", "false", "2026-12-01T08:00:13.000Z"),
        result("toolu_other", "Exit code 1", "2026-12-01T08:00:14.000Z", error=True),
    ]
    if retried:  # the archived push is tried again and goes through: that error is fixed
        out += [
            use("toolu_arch2", "git push origin side", "2026-12-01T08:00:15.000Z"),
            result("toolu_arch2", "Everything up-to-date", "2026-12-01T08:00:16.000Z"),
        ]
    if notified:
        out.append(
            {
                "type": "queue-operation",
                "operation": "enqueue",
                "timestamp": "2026-12-01T08:05:00.000Z",
                "content": "<task-notification>\n<task-id>bjob1</task-id>\n<status>completed</status>\n</task-notification>",
            }
        )
    return [*out, fx.assistant("R: waiting on CI", "2026-12-01T08:06:00.000Z"), *fx.trailer()]


def show(state: str = "active", sub: str = "running", result_word: str = "success") -> str:
    """`systemctl --user show` output of the one unit."""
    return f"Id={UNIT}\nLoadState=loaded\nActiveState={state}\nSubState={sub}\nResult={result_word}\n"


SHOW_ARGV = ("systemctl", "--user", "show", UNIT, "-p", "Id,LoadState,ActiveState,SubState,Result")
RUN_ARGV = (
    "gh",
    "run",
    "list",
    "--commit",
    FULL,
    "--repo",
    REPO,
    "--json",
    "databaseId,name,status,conclusion,url",
    "--limit",
    "20",
)
REV_ARGV_SUFFIX = f"{SHORT}^{{commit}}"


def runs(status: str = "completed", conclusion: str = "success") -> str:
    """`gh run list --json` output with one run."""
    return f'[{{"databaseId":1,"name":"ci","status":"{status}","conclusion":"{conclusion}","url":"https://github.com/{REPO}/actions/runs/1"}}]'


class Box(FakeRunner):
    """A FakeRunner whose answers can change between loads; `git rev-parse` answers the full sha for any cwd."""

    def run(self, argv: tuple[str, ...], timeout: float = 10.0) -> CommandResult:
        """Answer rev-parse itself, the rest from the table."""
        if argv[:2] == ("git", "-C") and argv[3] == "rev-parse":
            self.calls.append(argv)
            return ok(argv, FULL + "\n")
        return super().run(argv, timeout)
