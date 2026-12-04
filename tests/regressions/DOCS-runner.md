# Runner regressions

One row per bug, ids global and never reused. The row's test is named `test_t<N>_...`.

Split by id so each file stays under 15,000 bytes. This file holds T2629 and up; add new rows here (start a new range file when it nears 15,000 bytes). Older rows:

- T1 to T1888: `DOCS-runner-t1-t1888.md`
- T1889 to T1969: `DOCS-runner-t1889-t1969.md`
- T1970 to T2099: `DOCS-runner-t1970-t2099.md`
- T2100 to T2197: `DOCS-runner-t2100-t2197.md`
- T2198 to T2429: `DOCS-runner-t2198-t2429.md`
- T2430 to T2518: `DOCS-runner-t2430-t2518.md`
- T2519 to T2628: `DOCS-runner-t2519-t2628.md`

| Id | What went wrong | Test |
| --- | --- | --- |
| T2629 | After a health tick read kilo-gateway's `testStatus` as no longer `expired` (OmniRoute resets it), the gateway put the logged-out provider back in `free-best`, and its first request answered 401 to three no-limit children. The gateway's dead-provider check (`omniroute_offload/_gw_combo._logged_out`) now also counts a login as gone while all its keys read `invalid` or its last error is `unauthorized`/`expired` and newer than its last success. A free model's 401 that still gets through (`retry.FREE_BUSY`) now waits on the bounded ladder like a cooldown instead of spending the crash budget. | tests/runner/test_t2629_free_login_gone.py; ~/src/utils omniroute_offload/tests/test_gw_combo.py::test_a_login_stays_dead_when_omniroute_resets_its_test_status |
| T2631 | Free turns outgrew small free models: pi compacts only between prompts, so one long turn grew past 32K tokens (12 of 42 pi turns peaked over it, the largest at 70K), and the gateway had to keep every 32K model out of `free-best`. pi is now told a 32K window (`piturn.WINDOW`); `pi/fit.ts` clips each tool result to its head and tail and cuts every request to the window (oldest results first, the task and the newest messages kept); the board's prompt drops lines it already said and names big AGENTS.md / CLAUDE.md files instead of loading them | tests/runner/test_t2631_free_fits_32k.py |
| T2632 | 15 public children of the `Tier: free` no-limit umbrella rested `paused_limit` for about 4.9 days: with the free models out, their turns fell to the Claude plan route and waited for the weekly limit, though free work uses no Claude limit. `chain.free_child` (the `free_first` mark, or a `direct` verdict for a child first checked while the harness was out) never takes the plan: with the free models out it waits `FREE_WAIT` (300 s, `paused_retry`, kind `gateway`), and `rest.pause` reads a child held before the fix as that timer, not as days | tests/runner/test_t2632_free_never_plan_held.py |
| T2634 | 28 children of the no-limit umbrella sat `paused_retry`, most due up to an hour earlier, three at a time released: a drive looked at resting children only when it began, then waited for every running child, so a due one idled until the slowest sibling ended. `Pool.wait` now runs `rest.revive` every `REVIVE` (30 s), which starts each resting child whose wait is over while its siblings still work | tests/umbrella/test_t2634_revive_mid_drive.py |
| T2637 | kilo-gateway's logged-out login answered 401 to three no-limit children (daily-limits, sufler, plc-lab) before such a 401 waited on the retry ladder; each spent its crash budget and sat `failed` for good. `revive.gateway_again` sends a child failed on `retry.FREE_BUSY` back to work once (resting due now on its stage, fresh crash and retry counts), so a running drive, a drive's end or a server start picks it up | tests/umbrella/test_t2637_gateway_revive.py |
| T2642 | A free child's gate job (fifteen-dollar-siege's `scripts/test.sh`) looped 3.5 h and wrote 510 MB of the same refusal: siege's `hold_build_lock` execs `buildlock.sh bash scripts/test.sh`; the wrapper ran it unlocked with the shims first on PATH (T2165), so the script found the godot shim and wrapped itself again, one `exec` after another. The wrapper keeps the script it ran unlocked in `TODOIMPL_BUILD_SCRIPT_UNLOCKED` and holds the lock for the whole script when the same command comes back. | tests/runner/test_runner_buildlock_refuse.py |
