# App-error regressions, T1 to T2450

One row per bug, ids global and never reused. The row's test is named `test_t<N>_...` (pytest) or titled `[T<N>] ...` (vitest). The feature is `DOCS-errors.md`.

This file holds the rows with ids T1 to T2450 only; the newest rows (T2572 and up) and the list of every range are in `DOCS-errors.md`.

| Id | What went wrong | Test |
| --- | --- | --- |
| T2009 | An app error produced no card: nothing turned an open error of a source into one ticket on the repo's card and started it | tests/errors/test_loop.py |
| T2010 | The same error made a second ticket on every tick, and a lost ledger made a duplicate instead of finding the ticket by its `Error-Signature:` line | tests/errors/test_loop.py |
| T2011 | A ticket made while weekly usage was high was forgotten: the gate is checked on every tick, so the card starts after the reset or when credits are back | tests/errors/test_loop.py |
| T2012 | A burst of errors in several repos started every card at once and overshot the usage limit: at most one card starts per tick | tests/errors/test_loop.py |
| T2013 | Free models were allowed by the gate but the card stayed on the plan: the ticket now gets `Tier: cheap` before it starts for that reason. Reversed by T2445 | tests/errors/test_loop.py |
| T2014 | A card at work, failed or at its gate was started again, and a shipped cycle with parts left never began its next cycle | tests/errors/test_loop.py |
| T2015 | A part the session never ticked was started again forever: at most three starts per ticket | tests/errors/test_loop.py |
| T2016 | The count in the ticket was rewritten on every tick (note spam): only a changed count writes the `Seen:` line | tests/errors/test_loop.py |
| T2017 | A shipped fix was never reported to its source: the resolve hook runs after Ship, a failing hook is retried, `fixed_build` is the build of the pushed commit | tests/errors/test_loop_fixed.py |
| T2018 | A report from a build older than the fixed one reopened a fixed error; one from the fixed build or newer did not | tests/errors/test_loop_fixed.py |
| T2019 | With no build ids in the source, an old event the phone sent late reopened a fixed error: only an event after the install counts | tests/errors/test_loop_fixed.py |
| T2023 | The board had no status for "fix pushed, wait for the phone, then update the app" | tests/board/test_board_appfix.py |
| T2024 | A card holding app-error tickets looked like any other card | tests/board/test_board_appfix.py |
| T2027 | The Done card of a shipped cycle keeps the signature line of what it shipped and counted as the open ticket: a regression got no new ticket and the loop tried to start a Done card | tests/errors/test_loop_fixed.py |
| T2408 | Automatic merging can fold an app-error ticket into a combined note: proof that the loop still finds it by its `Error-Signature:` line, keeps its `Seen:` count current and makes no second ticket | tests/errors/test_loop_merged.py |
| T2410 | Every stall over 60 s on this repo's own cards (2026-11-20, up to 521 s) was the gate, and a commit right after a green `make fast` ran the whole gate a second time through pre-commit. `make fast` now stores the tree key it started on; the hook skips the gate for a tree that already passed, and any edit (untracked too) makes it run again | tests/test_fast_stamp.py |
| T2428 | `flutter test` in app/ started one isolate per two cores under the 2 GiB capped.sh scope: isolates were OOM-killed ("Cannot close sink while adding stream"), the run still exited 0 and held a build slot 62 s. app/dart_test.yaml pins concurrency 3 (38 s, all 187 pass) | tests/test_app_test_concurrency.py |
| T2434 | `make fast` failed `test_t1852` once under load: four service tests built the backend with its loops on and stopped only the cache, so the real API-key monitor kept running in the xdist worker; it re-checks whenever a key file changes and wrote a non-ok status into the process-wide key cache while `test_t1852` ran, the credits route read unusable and the card paused without the exhausted mark. The root conftest now stops every key monitor a test started and fails a test that leaves one running | tests/service/test_service_build.py |
| T2435 | `test_t2412` ran pytest in a subprocess that inherited `TODOIMPL_TEST_SHARD` from `make test-shard`: when the shard split moved, its shard of tests/usage and tests/credits was empty and pytest exited 5. The subprocess now runs without the shard variable | tests/test_basetemp_footprint.py |
| T2437 | The wrong repo got a slow step. Now the right repo gets it. | tests/errors/test_slowstep.py |
| T2441 | The board cut the name of a job. Now it reads the full script. | tests/runner/test_runner_bgwait.py |
| T2445 | Error tickets were sent to free models: the start gate's last reason was `free` (public repo, gateway up), which added `Tier: cheap` to the ticket. kuhy (2026-11-21): free models are too dumb to fix errors. The gate now has only `weekly` and `credits`, and a card whose body holds an `Error-Signature:` line is never cheap, so tickets that already carry the line stay on the plan | tests/errors/test_no_free_models.py, tests/errors/test_gate.py |
| T2449 | The board mixed up two jobs. Now it reads the start time. | tests/runner/test_runner_bgwait.py |
