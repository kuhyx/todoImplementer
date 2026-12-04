# App-error regressions

One row per bug, ids global and never reused. The row's test is named `test_t<N>_...` (pytest) or titled `[T<N>] ...` (vitest). The feature is `DOCS-errors.md`.

Split by id so each file stays under 15,000 bytes. This file holds T2572 and up; add new rows here (start a new range file when it nears 15,000 bytes). Older rows:

- T1 to T2450: `DOCS-errors-t1-t2450.md`
- T2451 to T2571: `DOCS-errors-t2451-t2571.md`

| Id | What went wrong | Test |
| --- | --- | --- |
| T2582 | Other apps' error tickets (kartka's card full of them) started by themselves while kuhy's cards ran, on whatever model, and a new ticket raised the priority kuhy gave the note (the todo app keeps the higher). A card of only other apps' reports now starts by itself only when no other run works, is queued or paused, runs on Sonnet 5.5 (`extra.ticket_model`, the credits route too), counts as low, and its tickets are filed low; the board's own tickets keep going first. | tests/errors/test_t2582_app_tickets_last.py, tests/repotask/test_t2582_ticket_model.py |
| T2592 | The merged umbrella "Fix perf.slow slow wait across apps" (five kartka tickets) showed `medium`, so it sorted above kuhy's low cards and his Start of one asked about it; a kuhy child merged among app tickets read as `app`. A card's priority now goes through `lane.priority`, and a merged note's lane is the best of its open members | tests/service/test_t2592_app_cards_low.py |
| T2622 | The kartka repo card bcf6a474-0 ran its spec turns on the free models although its open part was an app-error ticket: the free gate read only the run's stored note body, while the ticket's `Error-Signature:` line reached the prompt through the repo task's parts. The drive's snapshot now records `error_fix` in `priority.json` from every open part, the route chain reads it, and the board's Start check joins the parts' bodies | tests/runner/test_t2622_free_parts.py |
| T2623 | About 30 `fix nolimit.red` cards sat on the board, one per no-limit red, each waiting on the plan. They now fold into one `Tier: free` umbrella note in the todo app (the errors loop adds each red as a child, the old notes close), the umbrella's public children take the free route first, and the note is found again as the live todo app shows it | tests/errors/test_t2623_one_nolimit_note.py, tests/errors/test_t2623_loop_files_reds.py, tests/umbrella/test_t2623_free_tier.py, tests/runner/test_t2623_free_first.py |
