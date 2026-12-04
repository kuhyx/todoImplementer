# todoImplementer spec: decisions (kuhy, final)

Split out of `DOCS-spec.md` (stage machine, status, actions, endpoints, cards, run dirs, sessions, usage, autonomy).

## Decisions (kuhy, final)

- **Q1** Name `todoImplementer`; private GitHub repo `kuhyx/todoImplementer`, created only when told.
- **Q2** The todo app is the only task store, through its MCP (`http://127.0.0.1:8735/mcp`, Streamable HTTP, bearer
  token in `~/.config/todo-mcp/tokens`). Tools: add_task, list_tasks(repo?, status?), get_task, update_task,
  close_task(id, evidence), search_tasks; ids are 8-char prefixes. Never read BACKLOG.md; never edit `~/src/todo`.
  Run state (assignee, stage) lives in `~/.cache/todoImplementer/<item id>/` (`$TODOIMPL_HOME` overrides the root).
- **Q3** Loopback server 127.0.0.1:8786 as a `systemctl --user` unit, linked from the control-panel manifest, and
  published at `https://agents.kuhy.duckdns.org` by extending `publish_caddy_site.sh`.
- **Q4** Stages: Spec (only if the note lacks done/verify/done_check) -> Plan (`plan.md` with acceptance criteria)
  -> Implement (git worktree per task; its prompt ends with a self-check: Claude walks plan.md's criteria and states
  done / not done for each) -> Live check (Claude runs the LIVE changed app or script and reports what it saw per
  criterion; tests and reading code do not count) -> Checks (the server runs done_check, tests, pre-commit via
  `capped.sh`) -> Gate (kuhy) -> Ship (rebase on origin/main, recheck, commit with `Todo: <id8>` trailer, push,
  close_task with the live-check report and the checks' output tails as evidence, remove worktree). CHANGE
  2026-11-05: no AI review loop and no verify/proof stage, ever. Screenshots are allowed, video is not. Excluded for good, never added to any backlog: video
  recording, remote hosts, meetings, Windows/macOS.
  Live check verdict (kuhy, 2026-11-07; a `(kuhy)` criterion blocks it, DOCS-asks.md): one done criterion is enough: the run goes on to Checks and the open ones
  become one follow-up note (retried on a timer, never Needs you, no turn spent). Every start judges failed live checks
  again from their stored report, so a rule change reaches old runs. Least effort lists question cards first.
- **Q5** Automatic: everything up to and including Ship. kuhy's clicks: Spec OK, Start, Cancel, lesson approval.
  CHANGE 2026-11-19 (T2060): no Ship click, no Ready to ship column: a green card ships itself (DOCS-landing.md,
  "Ship by itself"); the 2026-11-08 Auto-ship tick is gone. CHANGE 2026-11-09: sessions land their own work
  (DOCS-landing.md). Never force-push; never edit kuhy's checkout.
- **Q6** Headless `claude -p` with stream-json, resume by session id, live feed (SSE), a Send-to-Claude box, a "copy
  resume command" button (`cd <worktree> && claude --resume <id>`); never open a terminal on :0.
- **Q7** No cap on concurrent runs (kuhy, 2026-11-05: the tool exists to run many at once): every Start drives at once. Sonnet runs every card role, Opus only when kuhy picks it (T2615; cheap notes: Sonnet manager, `DOCS-tiers.md`), Haiku classifies. A plan limit pauses
  all runs and resumes at `resetsAt`, or goes on the free API credits (`DOCS-credits.md`); never overage. Cost per task.
- **Q8** Lessons go to `~/.claude/skills/*` via `skill_lesson.py add`, only after kuhy approves a lesson drafted on
  each gate rejection. The UI shows which skills a run loaded. No skills inside this repo.
- **Q9** Board columns Backlog / Running / Needs you / Done (a shipping card is in Running); a card per task, grouped or filtered by
  repo; click opens a side drawer (live feed, plan, diff, live-check report, checks, actions). Tokens from `@kuhyx/web-ui` and the
  unified-design-system warm palette; no invented colours; looks unlike the predecessor's list UI.
- **Q10** Assignee `human` or `claude`. A note with no `repo` is in kuhy's Yours lane. Claude can hand a task to kuhy,
  naming exactly what it needs (needs kind `handed_to_you`).
- **Q11** Done = open the page, see every open note grouped by repo, start at least 3, they run in parallel worktrees with live
  feeds, each ships itself with plan + a live-check report + green checks: it pushes and closes.
- **Q12/Q15** Public without VPN: per-device cookie from a pairing QR (no OAuth client; `DOCS-phone.md`);
  the server binds 127.0.0.1, checks Origin and a CSRF token on every POST; Caddy rate limit.
  Secrets in `~/.config/todoImplementer/` mode 0600. A handoff script covers the OAuth client (no API exists).
- **Q13** Full control from a phone; layout works at 390x844.
- **Q14** The public host is `agents.kuhy.duckdns.org`.
- **Q16** Repo rules: 250 lines per file; every bug is a row in `tests/regressions/*.md` plus a test tagged with its id
  that is red first; hermetic tests (temp HOME; shims for `claude`, `git push`, the todo MCP); JSON Schemas in
  `contracts/` validated by server and web tests; ONE server-computed status per task; actions only when they can
  succeed; a change shows within 100 ms, a wait of 1 s or more shows a loader naming what it waits on.
- **Q17** Spec: Claude posts open questions as cards (`Q<n>` title, body, recommended answer); kuhy answers; the "Spec
  OK" click starts Plan.
