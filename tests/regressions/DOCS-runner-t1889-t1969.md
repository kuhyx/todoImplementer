# Runner regressions, T1889 to T1969

One row per bug, ids global and never reused. The row's test is named `test_t<N>_...`.

This file holds the rows with ids T1889 to T1969 only; the newest rows (T2629 and up) and the list of every range are in `DOCS-runner.md`.

| Id | What went wrong | Test |
| --- | --- | --- |
| T1901 | State, mark, setting and plan files were written with tmp + rename but no fsync, so a power cut could leave an empty or torn JSON; every writer now goes through `todoimpl.atomic` (file sync, rename, directory sync) | tests/test_atomic.py |
| T1890 | The transient-retry regex matched a bare `API Error` and `timed out` and the backoff then waited for ever, so a permanent 4xx or a tool timeout looped without end; the regex now names only 5xx, overload, connection and request timeouts, and a server-side API error (5xx, overloaded) is retried `retry.MAX_API_RETRIES` times, then the run rests failed with the reason (outages and the todo-app and follow-up waits stay unbounded: DOCS-resilience) | tests/runner/test_runner_retry_cap.py |
| T1893 | No turn had a wall-clock limit: a claude that hung (or a worker wait that never ended) kept a run in `implement` for ever; the turn host now stops it after `$TODOIMPL_TURN_TIMEOUT` seconds (default 4 h, carried in the invocation file so it survives a server restart), writes `timeout` in the exit record and the reason in the stderr log, and the run retries | tests/runner/test_runner_turn_timeout.py |
| T1894 | The Haiku one-shots (merge classifier, lesson drafter) ran with kuhy's whole `~/.claude` (user hooks, skills, plugins, rules, every tool), so each call paid for thousands of tokens of setup it never used, and their cost was not recorded anywhere; they now run through `runner/oneshot.py` with no settings sources, no MCP, no skills, no tools, low effort, a scratch cwd, read claude 2.1's JSON event array, and append cost and tokens to `oneshot-usage.jsonl` | tests/runner/test_runner_oneshot.py |
| T1924 | 14 umbrella children of archived repos (push 403) kept running and failing, and a child could not be taken off the note without renumbering the rest; a `- [-]` box now drops a child (treated as done, never ticked, out of the record and its round, its turn stopped), and a child whose repo gh reports archived is dropped when claimed | tests/umbrella/test_flow_dropped.py |
| T1920 | Even with T1889, the live board (older build) re-ran the checks after a restart while the old `make fast` still ran; both `make test` runs shared `.coverage.*` in the worktree and the gate reported 53 %; `make test` now keeps its coverage data in its own temp dir, so overlapping runs cannot clobber each other | tests/test_makefile_coverage.py |
