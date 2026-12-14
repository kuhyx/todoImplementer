# Runner regressions, T1 to T1888

One row per bug, ids global and never reused. The row's test is named `test_t<N>_...`.

This file holds the rows with ids T1 to T1888 only; the newest rows (T2629 and up) and the list of every range are in `DOCS-runner.md`.

| Id | What went wrong | Test |
| --- | --- | --- |
| T1204 | Retry waits were not 1 min, 5 min, 30 min, then hourly | tests/runner/test_runner_selfheal.py |
| T1205 | Network, 5xx and overload text was not told apart from a crash | tests/runner/test_runner_selfheal.py |
| T1206 | The stderr log of a turn was never read | tests/runner/test_runner_selfheal.py |
| T1210 | The fresh-session handoff dropped the self-check and the live-check report | tests/runner/test_runner_selfheal_env.py |
| T1211 | state.json was replaced without an fsync of its directory | tests/runner/test_runner_selfheal_env.py |
| T1214 | A card waiting to retry showed the bare stage, not when and why | tests/board/test_board_board.py |
| T1225 | Retry of a failed ship restarted the whole run | tests/runner/test_runner_tagless.py |
| T1108 | Criteria that can only pass after the ship (or need the phone) had no `- [~]` row and failed the live check | tests/runner/test_runner_parsing.py |
| T1109 | One criterion still open after the live fix sent a card with the rest done to Needs you instead of accepting it partly with one follow-up note | tests/runner/test_runner_live.py |
| T1110 | The live-check parser dropped rows without a dash, with `**C1**` or without a colon | tests/runner/test_runner_parsing.py |
| T1813 | A follow-up note listed only the open criteria with no link back, so it read as if the earlier task did nothing | tests/runner/test_runner_live.py, web/src/components/sections.test.ts |
| T1814 | A done_check written as a sentence ran as a bash command, so its run could never pass Checks | tests/runner/test_runner_checks.py |
| T1817 | A server restart or deploy reaped the running claude turns and reran them: the turn was a child pipe of the server, so changing the server affected live sessions | tests/runner/test_runner_detach.py, tests/runner/test_runner_launch.py, tests/runner/test_runner_adopt.py, tests/deploy/test_deploy_script.py |
| T1850 | A plan limit paused every run although the Max plan's free API credits could pay: credit turns (Agent SDK, sonnet) now take over while the limit is active, the setting is on and the key is usable, and only then | tests/runner/test_runner_credits_flow.py, tests/credits/test_credits_units.py, tests/service/test_service_credits.py, tests/board/test_board_actions.py |
| T1852 | A credit-balance error read as a transient "API Error" and would have looped in backoff; credits running out now pauses until the plan limit resets and says so | tests/runner/test_runner_credits_flow.py, tests/service/test_service_credits.py |
| T1853 | A plan turn that started spending overage (money) ran on to its end; the overage guard kills it at once, pauses runs and raises a banner | tests/runner/test_runner_credits_flow.py, tests/runner/test_runner_credit_units.py, tests/service/test_service_credits.py |
| T1856 | A note titled MANUAL WORK REQUIRED: could be started on Claude; it is human work with a disabled start | tests/runner/test_runner_manual.py, tests/service/test_service_credits.py |
| T1836 | Checks and git ran with the server's `VIRTUAL_ENV` and `.venv/bin` on `PATH`, so a target repo's pre-commit used the server's python and broke | tests/runner/test_runner_checks.py |
| T1839 | A clone in a differently named directory (kuhyx/todo-app at ~/src/todo) was "not cloned": the runner looked up the bare name, so the origin scan never ran | tests/board/test_board_repo_path.py |
| T1860 | A new task worktree lacked the git-ignored, machine-local android/local.properties (chaquopy.buildPython), so tunedeck's gate and ship failed; the runner now copies a named list of ignored machine-local files (by file name at any depth since T2687) | tests/runner/test_runner_worktree_local.py |
| T1883 | The umbrella manager armed a Monitor on `pgrep -f <worker path>` (matches itself, never ends) and ended its turn with `R:` before any CHILD line; its prompt now says to poll with short Bash calls and never end the turn early | tests/prompts/test_umbrella_wait.py |
| T1884 | A free worker's "no edit" issue line held the last 500 chars of its log, which were Claude Code startup warnings, and left `model` null; the warnings are dropped and the model is read from the log | tests/umbrella/test_freeworker.py |
| T1886 | The server's round checks ran `pre-commit run --all-files` in a fresh child worktree with no `.venv`, so the hooks failed ("Executable `.venv/bin/python` not found") and the width could never double; the manager prompt now says to build the environment first | tests/prompts/test_umbrella_wait.py |
| T904 | Cancel abandons the note, so the poll skips it, yet a cancelled closing run's Restart said "auto close is off, or the first tick has not run" | tests/board/test_board_closing.py |
