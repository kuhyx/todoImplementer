# Runner regressions

One row per bug, ids global and never reused. The row's test is named `test_t<N>_...`.

Split by id so each file stays under 15,000 bytes. This file holds T2670 and up; add new rows here (start a new range file when it nears 15,000 bytes). Older rows:

- T1 to T1888: `DOCS-runner-t1-t1888.md`
- T1889 to T1969: `DOCS-runner-t1889-t1969.md`
- T1970 to T2099: `DOCS-runner-t1970-t2099.md`
- T2100 to T2197: `DOCS-runner-t2100-t2197.md`
- T2198 to T2429: `DOCS-runner-t2198-t2429.md`
- T2430 to T2518: `DOCS-runner-t2430-t2518.md`
- T2519 to T2628: `DOCS-runner-t2519-t2628.md`
- T2629 to T2669: `DOCS-runner-t2629-t2669.md`

| Id | What went wrong | Test |
| --- | --- | --- |
| T2676 | The no-limit runner cut todoImplementer's gate `make fast` at its 60 s step limit whenever a change reached many tests (perf.slowstep, slow-nolimit-gate, 4x from 2026-11-28); a0aa663f-4's free session split `make a b` targets instead, which `make fast` never has, and broke test_t2588. A CLAUDE.md `gate-steps` bullet now prints the gate as one command per line and `nolimit/run.py` runs each as its own `gate` step (with a bump too, T2617); this repo's `scripts/gate_steps.sh` lists `make private/md/web-build/web-test`, every `make fast-chunk N=k` and `make fast-finish` (or the 16 shards and `make test-cov`). | tests/nolimit/test_t2676_gate_steps.py |
| T2683 | kuhy's high cards (ab42e0a7-0, d3142f69-0) crawled through APK builds behind low automatic cards (2026-12-07, load 40-50): the build queue went in strict arrival order. A waiter now counts every held ticket (never cut) and every waiter of a higher rank (high, medium, low from `<run>/priority`, which the board writes at drive start, turn start and a priority pick; unknown is medium; then arrival). One that waited `buildqueue.AGED` (10 min, by its ticket's `since`, kept across a park and a board restart) ranks as high. Same protocol in `buildqueue.py` and `buildlock_queue.sh` | tests/runner/test_t2683_build_priority.py |
| T2687 | Card 3ee7a119-0 (2026-12-08): 6 of 6 children of an Android umbrella waited on kuhy. A board worktree got only `local.properties` and `android/local.properties` at the repo root, so an app under `app/android` or `daily-limits/app/android` had no `key.properties` (phone_deploy exit 36, and a deny rule stops a session copying it), and the todoImplementer and tutor apps had no ignored `lib/config/firebase_local.dart` (`flutter test` did not compile). kartka's session wrote a throwaway signing key instead. The runner now copies every ignored `local.properties`, `key.properties` and `firebase_local.dart` at any depth (wholly ignored dirs are not walked), and replaces a worktree `key.properties` that differs from the main clone's | tests/runner/test_runner_worktree_local.py |
| T2697 | A fake build ran on for days after its test had failed | tests/runner/test_t2697_fakes_end.py |
| T2698 | A slow build of a repo without a remote was filed against another | tests/runner/test_runner_heavybuild.py |
