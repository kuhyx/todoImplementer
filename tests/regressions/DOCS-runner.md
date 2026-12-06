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
| T2670 | Free children of a0aa663f-0 failed on their first request (2026-12-04): a0aa663f-2 resumed a pi session of 315 messages, and `pi/fit.ts`, with every old tool result emptied and every old text cut, still sent 209K characters against a 67K budget (gateway: "Input exceeds maximum input tokens ... 37105"; a0aa663f-1 and -3 the same). pi's compaction, itself a request over the window, never ran. `fit` now clips the tail's results to 3,000 characters, then drops the oldest whole messages after the task (never a tool result without its call) behind one note, then clips harder. a0aa663f-4 spent its three crash retries on a gateway member whose model was gone ("404 ... does not exist. (reset after 2m)"): `retry.FREE_BUSY` read only resets in seconds; minutes and hours now wait on the ladder like a 429 | tests/runner/test_t2670_free_long_session.py |
| T2671 | a0aa663f-12 and -15 (draft-studio) failed their deploy with exit 128, "Diverging branches can't be fast-forwarded" (2026-12-05): kuhy's `~/src/draft-studio` held his own unpushed "Add the MIT license" commit while origin had moved 4 commits on, so the deploy's `git pull --ff-only` could never succeed and every child shipping to that repo failed. `deploydiverge` now reads that refusal in the deploy's tail and, on a clean checkout, fetches and rebases kuhy's commits onto the upstream (kept on top, never pushed), then runs the deploy once more; a dirty checkout or a conflicting rebase (aborted) leaves the checkout as it was and the deploy fails as before | tests/runner/test_t2671_deploy_diverged_checkout.py |
| T2672 | 04ad52f9-66 (phone-focus-mode) failed "Checks went red after the rebase on origin/main: pre-commit" three times in two minutes after a Retry (2026-12-06). Its session had pushed c2fcdb1 on 11-29, so Ship took the T1964 path (work the session landed itself), which runs the checks on the worktree's HEAD with no rebase: that tree was 15 commits behind origin, and dependency-freshness named the very Flutter and kuhy_credit pins origin had bumped on 12-05. The free fix turns could not see the red either and answered "D:". That path now fast-forwards the worktree to origin before the checks; the session's own commit stays the shipped one | tests/runner/test_t2672_landed_checks_origin_tree.py |
| T2673 | a0aa663f-17's free session (tutor, 2026-12-05 14:36) cleared a stale build with `rm -rf build .dart_tool ~/.pub-cache/hosted/pub.dev ~/.cache/flutter`, wiping the packages of every Flutter repo on the machine; tunedeck's deploy (a0aa663f-5) then failed exit 34 on each Retry ("Error when reading ../../.pub-cache/hosted/pub.dev/audio_service-0.18.19/..."). Deny rules match a command's first words only. Every Claude turn now carries a PreToolUse Bash hook (`hooks/cache_guard.py`) and every pi turn the same check in `pi/guard.ts`: an `rm` of `~/.pub-cache`, `~/.cache/flutter`, `~/.gradle`, `~/.m2`, `~/.npm`, `~/.cargo`, `~/.cache/pip`, pnpm or fvm, or a `pub cache clean`, is refused with a reason that points at worktree paths or a worktree-local cache | tests/runner/test_t2673_shared_cache_guard.py |
| T2674 | a0aa663f-18 (dufs-cloud) stopped on "Unresolved conflicts in .../a0aa663f-18/wt" (2026-12-06): free sessions had written their plan.md and live_check.md at the worktree's root as well as in the run dir, Ship's `add --all` committed them to origin (b12b68d, 1a1ac25), and the next child's rebase conflicted on both. `ship._drop_scratch` now puts those two root files back as the merge base had them (a new one is removed) before the squash commit, unless the item's title or body names them. | tests/runner/test_t2674_ship_scratch.py |
