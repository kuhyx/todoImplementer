# No-limit runner regressions

One row per bug or required behaviour, ids global and never reused. The row's test is named `test_t<N>_...`
(pytest) or titled `[T<N>]` (vitest). Feature: `DOCS-nolimit.md`.

| Id | What went wrong | Test |
| --- | --- | --- |
| T2540 | Nothing worked on kuhy's repos while no Claude route ran (kuhy, 2026-11-27). The runner visits only real checkouts under the src root (a `.git` directory, not a linked worktree) whose origin is `kuhyx/*`: a fork or a local-only clone is never pushed or ticketed | tests/nolimit/test_nolimit_repos.py |
| T2541 | The program works only when no other route has room | tests/nolimit/test_nolimit_trigger.py |
| T2542 | A step may never run past 60 s: it runs under capped.sh and `timeout`, is cut at the limit and counts as slow (one `slow-nolimit-<step>` ticket per repo and step), never as red | tests/nolimit/test_nolimit_steps.py, tests/nolimit/test_nolimit_run_edges.py |
| T2543 | The runner must never touch kuhy's `~/src/<repo>` working tree: only `git fetch` and `git worktree add` run there; every fix is committed in `<run root>/nolimit/<repo>` on `nolimit/<date>`, and `--no-push` keeps it there | tests/nolimit/test_nolimit_run.py |
| T2544 | A red gate must not leave its fix commit behind or file the same failure twice: the commit is discarded and each failing test is one record of `app-errors/nolimit.json` whose count goes up | tests/nolimit/test_nolimit_run.py |
| T2545 | A green gate pushes the fix fast-forward only (a moved origin is never overwritten) and runs the repo's CLAUDE.md deploy; the repo's earlier failures are marked resolved | tests/nolimit/test_nolimit_run.py |
| T2546 | The runner must stop the moment a Claude route opens: the trigger is asked again before every step | tests/nolimit/test_nolimit_run_edges.py |
| T2547 | One repo per tick, in name order, a new cycle after the last repo; an inactive trigger visits none | tests/nolimit/test_nolimit_tick.py |
| T2548 | `/api/usage` carries the runner's row (`nolimit`: on or off, last repo, last result), valid against `contracts/nolimit.schema.json` | tests/service/test_service_nolimit.py |
| T2550 | The first real run filed a false ticket: `eslint --fix .` crashed on a repo whose lint targets `src` (typed rules over files outside the TS project). eslint and prettier now fix only the paths the repo's own `package.json` scripts run them on, and nothing when no script runs them | tests/nolimit/test_nolimit_fixes.py |
| T2584 | After a green gate the repo's `coverage-gaps` files one ticket per uncovered file (at most 10 per visit), counting up on the next visit; an unreadable report is one ticket; the report file never reaches a commit | tests/nolimit/test_nolimit_repo_steps.py |
| T2585 | Prune removes only ended cards' clean worktrees, deletes a branch only when its tip is on origin, never touches a busy card, waiting card or kuhy's checkout | tests/nolimit/test_nolimit_chores_git.py |
| T2586 | Rebase moves a waiting card's clean tree onto origin; a conflict aborts with the tree as it was and files one ticket that counts up; dirty, busy and ended cards are skipped | tests/nolimit/test_nolimit_chores_git.py |
| T2587 | Setup installs every lockfile at the root or one dir down (pnpm, uv, pub), which warms the shared caches | tests/nolimit/test_nolimit_repo_steps.py |
| T2588 | A pin bump is pushed only when the gate stays green; a red one is dropped with a ticket; no freshness gate means no bump; a missing apply script is a ticket | tests/nolimit/test_nolimit_repo_steps.py |
| T2589 | The visibility chore refreshes missing and stale cache entries only, never-cached first; a missing tool is named | tests/nolimit/test_nolimit_chores_rest.py |
| T2590 | The context chore writes the next-turn file once per HEAD with commits, diff and failing tests, the prompt points at it; one chore per tick in rotation; `--chore` runs one now | tests/nolimit/test_nolimit_chores_rest.py |
| T2600 | `python -m todoimpl.nolimit.tick` died on an import cycle (`nolimit.context` -> `runner.checks` -> ... -> `prompts.nolimitctx` -> `nolimit.context`) while every test passed in pytest's import order. The context file name lives in the leaf `nolimit/ctxfile.py`; every `__main__` module is imported first, alone, in a fresh interpreter | tests/test_t2600_import_cycles.py |
| T2601 | The first live run on kcd2-dice-solver filed a false "unreadable report" ticket: its `test` writes no lcov report, only its `coverage` command does. The repo's own `- coverage:` command (not `n/a`) now runs before `coverage-gaps`; its exit code alone files nothing (`--cov-fail-under` exits non-zero exactly when there are gaps): only with no readable report is a red one the `nolimit-coverage` ticket; the visit drops the reports before the bump commits | tests/nolimit/test_t2601_coverage_first.py |
| T2602 | A live run on a build-your-x clone under 100 % coverage filed "found Required red": pytest-cov's `FAIL Required test coverage ...` matched the vitest file pattern. Only a `FAIL <file>.test|spec.<js/ts>` line names a vitest failure now | tests/nolimit/test_t2602_failure_names.py |
| T2616 | The visibility chore ran `free-llm-check-dir` on entries 20-24 h old, which the tool still answers from its own day-long cache without rewriting `at`: every repo in that window counted as failed and nothing refreshed (live C29: `refreshed 0, failed 80`). The chore's stale line is now the tool's TTL | tests/nolimit/test_t2616_visibility_ttl.py |
| T2617 | A kcd2 visit with a pin bump took 62.6 s (live C10): the suite ran once after the autofix commit and again after the bump commit, and the bump's gate tested the old installed versions. The bump now comes first, installs the new pins and the gate runs once on both commits; red drops the bump and gates the base to tell whose failure it is | tests/nolimit/test_t2617_one_gate.py |
| T2618 | No-limit steps ran at capped.sh's 10 % CPU while the board's own gate steps run at 20 % (`gatehost.STEP_ENV`): kcd2's suite took 14.2 s instead of 9.4 s, part of the 62.6 s visit (live C10). Steps now take the gate step's cap; after T2617 and this the same visit takes 33.5 s | tests/nolimit/test_nolimit_steps.py |
| T2630 | After the fold, three old "Fix nolimit.red ..." umbrellas stayed open, each holding one `slow-nolimit-*` child (a no-limit step the runner cut at 60 s): only `nolimit-*` counted as a no-limit finding, so the fold never emptied them. `marks.nolimit_key` now counts `slow-nolimit-` too (filed on the one note, folded out of old umbrellas, free on public repos), and the loop starts the one note by the free check or the gate, never as an ungated stall. | tests/errors/test_t2630_cut_nolimit_steps.py |
| T2633 | herosi (private) sat on the one free no-limit note `paused_limit` for days: the free models never run a private repo, so the note could only wait for the Claude plan for it. `errors/offfree.py`: the errors loop files a private repo's no-limit red as a part of its repo's card, `onenote.fold` never moves one in, and `evict` drops (`[-]`) each resting private child left on the note so it is filed anew on its repo's card | tests/errors/test_t2633_private_reds.py |
| T2694 | `nolimit-nightly.timer` runs the full tests of each repo on this PC, not on GitHub | tests/nolimit/test_nolimit_nightly.py |
| T2696 | The night run asks for the same memory as a gate step | tests/nolimit/test_nolimit_nightly.py |
| ff5f4800 | The night run makes no `ticket` for a step that a session cuts | tests/nolimit/test_nolimit_nightly.py |
| aa9ef870 | A step keeps each line that names a red test | tests/nolimit/test_nolimit_steps.py |
| d52a30df | The runner never runs a note of the build queue as a gate step | tests/nolimit/test_nolimit_steps.py |
| eac2e13d | A commit step never runs a note of the build queue | tests/nolimit/test_commit_prep.py |
| 76985112 | A step never waits for a dead screen | tests/nolimit/test_nolimit_deskless.py, tests/test_fast_stamp_steps.py |
| 172b9110 | The runner splits a long deploy into steps | tests/nolimit/test_nolimit_run.py |
| 5a02dfad | A test screen never waits for the dead card | tests/nolimit/test_nolimit_deskless.py |
