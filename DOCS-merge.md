# Merge similar tasks

Many open items ask for the same kind of work ("Make <app> text-free (textgate-rework)" in dozens of repos, or two
notes for one thing). Haiku suggests groups of them and the board merges each valid group into one note by itself
(T2406, kuhy 2026-11-20): no click, no strip on the web page or the phone, no page needed. Contract: `contracts/merge.schema.json`.
Code: `server/todoimpl/merge/` (`auto.py` is the loop), `server/todoimpl/http/merge.py`. The endpoints below stay;
neither page shows the groups.

## Automatic merge (`merge/auto.py`)

`AutoMerge` is one thread started with the server (`build_backend`, next to the other loops). Every 30 s a tick calls
`MergeService.refresh_if_due()` (a Haiku run in the background when notes are new or edited, see Suggestions), then
merges each stored group through `MergeService.merge()`, the same `merge/apply.py` path as the CLI. A page GET never
classifies or merges.

- A group with a member that has a live run waits: it is asked again next tick, never dropped, no backoff.
- `merge_reason` also reads the notes of each repo card. A repo card at work keeps its notes.
- A failed merge (todo MCP down, other merge running) is logged and retried after 60 s, doubling to
  1 h; a success or a group that left the suggestions clears its delay. A restart resets the delays.
- A dismissed group stays dismissed (`merge.json`, `dismissed`).
- After each merge the list is read again: a cut renumbers the section ids behind it.
- An app-error ticket may be merged: its `Error-Signature:` line travels in the combined body, so the errors loop
  still finds it, refreshes its `Seen:` line and makes no second ticket (T2408, `DOCS-errors.md`).

## Members are items

A member is a card (note section) id `<note id8>-<index>`, as everywhere (DOCS-spec.md, "Cards are items"). A note
without sections is one item. Candidates: open (`todo` / `in progress`), with a repo, title not `MANUAL WORK REQUIRED:`, not an error ticket (the errors loop puts each where its route says, T2623, T2641, `DOCS-errors.md`). A note with no repo can be named
by hand (CLI) next to members of one repo; it joins that repo (T2093).

Members may all be sections of one note. That is wanted: a repo's shared note holds unrelated tasks, so duplicates
sit side by side in it, and a task whose own `## ` headings split it into several cards is put back into one.

## Suggestions

- A one-shot Haiku call (`merge/classify.py` over `runner/oneshot.py`: `--strict-mcp-config`, no settings sources,
  skills or tools, `--effort low`, a scratch cwd, cost to `oneshot-usage.jsonl`): `claude -p --model haiku --output-format json`,
  role `classify` (read-only: `--disallowedTools` Edit/Write/NotebookEdit and git push), prompt starts with `override`,
  `CLAUDE_AUTO_CONTINUE=0`. Input: one line per candidate `id | repo | title | first 300 chars of the body`.
  Output: `{"groups": [{"ids": [...], "title": "...", "reason": "..."}]}`.
- Validated server-side (`parse_groups`): every id is a candidate, at least 2 distinct ids, a note in at most one
  group (a later group that reuses an id is dropped whole), title and reason are non-empty text, reason cut to its
  first line. Anything else is dropped; text that is not that JSON is a failed run.
- When: `MergeService.refresh_if_due()` runs from the auto loop (first tick at server start). It starts a background thread when notes are new or edited since the last run (`merge/incremental.py`; `merge.json`
  keeps `hashes`, a hash of the line the model saw per note) AND 10 minutes passed since it. Only those notes are sent,
  with the stored groups (title and ids) and the older ungrouped notes (id, repo, title) as context; the reply replaces
  the stored groups it overlaps and adds the rest. A removal alone asks nothing (ids and hashes are updated), an old
  `merge.json` without hashes gets one full run. Nothing waits on Haiku. A failed run keeps the old groups and retries after 10 minutes.
- Cached in `$TODOIMPL_HOME/merge.json`: `ids`, `at`, `groups`, `dismissed` (group fingerprints), `created`
  (fingerprint to merged note id). A restart with the same ids asks nothing.
- A group id is `sha256(sorted member ids)[:12]`. The view cuts a stored group to the members that are still
  candidates (fewer than 2 left: gone) and hides dismissed fingerprints. A merged group disappears because its
  members are closed.

## Endpoints (not task-scoped; Origin and `X-Todoimpl-Token` checked like every POST)

- GET `/api/merges` (a plain read): `{suggestions: [{id, title, reason, members: [{id, title, repo}], actions: [merge, dismiss]}]}`,
  biggest group first. `merge` is disabled, with its reason, while a member has a live run.
- POST `/api/merge/<group>/merge` and `/api/merge/<group>/dismiss`, empty body. Answer
  `{ok: true, new_id, suggestions}` (`new_id` null for dismiss) or the usual `{ok: false, error}`: 404 unknown group,
  409 `disabled` (live run) or `conflict` (another merge running), 502 `upstream_unavailable`.
- Served only when the backend has a `merge_service` attribute (`ServiceBackend` gets it in `build_backend`).

## What a merge does (`merge/apply.py`, one code path for the click and the CLI)

1. Refuse a live run: a member whose `$TODOIMPL_HOME/<card id>/state.json` has a stage outside `spec_wait`, `failed`,
   `paused_limit`, `cancelled`, `shipped` (so `gate`, `shipping`, `paused_retry` count as live). Rechecked on the POST.
2. All members in one repo: `add_task(repo, title = proposed title, priority = highest member)` appends ONE new
   section to the repo's note. Its body is `Tier: cheap` (if any member is cheap-tier, `runner/tier.py`), then each
   member's full text (title, blank line, body) under a `### <id>` heading. Level 3 on purpose: a `## ` line inside it
   would split the new card (`todo_mcp/items.py`). The id is the note id8, or the card id when two members are
   sections of one note. A `done_check:` line of a member is renamed `member done_check:` so the new card does not run
   one member's check; a note-level check not in the body is kept as such a line. The new card is found again
   by its title, so a title an open card of the repo already has gets ` (2)`, ` (3)`... (often a member holds it:
   a note split by its own headings, whose first part names the group). The title is one line of at most 200
   characters, the number included. An open card with that title and exactly the combined body is this merge's own
   earlier add (its answer was lost, or the server stopped before writing `merge.json`): it is taken, not added again.
3. Members in several repos: an umbrella note with no repo, created by the todo app's own CLI because the MCP's
   `add_task` needs a repo (`merge/umbrella.py`: `$TODOIMPL_TODO_NOTE`, default `dart run bin/todo_note.dart` in
   `$TODOIMPL_TODO_APP`, default `~/src/todo`, `--text <note> --by claude`). Exact format:

```
# <title>
Umbrella: per-repo
Tier: cheap        (any member cheap-tier: a Tier line or a text-free (textgate-rework) title)
- [ ] <repo> (<id>)
## <repo> (<id>)
<the original's full text>
```

   The note is fetched back from the todo app before any member is closed (fail closed). It has no repo, so the MCP
   list does not show it; the umbrella runner and kuhy's todo app do.
4. The new id, the title given and the member titles are written to `merge.json` (`created`) BEFORE any member is touched (for an
   umbrella right after the CLI returns, then it is fetched back: a todo app that has not synced yet fails the merge
   but a rerun does not make a second umbrella).
5. Members leave the board (`merge/remove.py`). A member section is CUT out of its source note with `update_task`
   (body without it) so it does not pile up as Done. A card id is `<id8>-<index>`, so a cut renumbers the sections
   after it: a note is cut only when no section at or after its first member has a run dir (any stage, members
   included). Otherwise that note's members are closed in place with `close_item` and evidence `merged into <new id>`
   (a `## [x]` section with a `closed:` line). A note left with no section and no text, or only done sections, is
   closed with `close_task` and that evidence. A whole-note member (no sections) is closed in place. The id of the
   new same-repo card is looked up again after the cuts (it may have moved up) and stored.
6. A rerun after a failure finds the ledger entry, creates nothing, and acts only on members that are still the very
   section recorded (same index and title, still open); ids that now name other sections are skipped.
7. A stored suggestion keeps the member titles Haiku saw; the view drops a member whose id now names another title.

## CLI

`python -m todoimpl.merge --group <id,id,...> --title <text> [--dry-run]` (from `server/`, or with
`PYTHONPATH=server`). A token is `abcd1234-N` (that section) or `abcd1234` (the note's only section; a note with
several is refused, name one). Prints `merged into <id> (repo|umbrella); removed N: ...; closed in place M: ...`; `--dry-run` prints the new
note's text and changes nothing. Exit 1 with the reason on a refusal. Uses `$TODOIMPL_HOME` for the run states.

## UI

None, on the web page (T2407) or in the phone app: a waiting group (live run, failed merge) draws nothing and merges
by itself; failures are in the server's journal (`todoimpl.merge.auto`).

## Tests

`tests/merge/` (chunk `merge` in the Makefile): text, classifier (a `claude` shim on PATH), store, apply against the
fake todo MCP, service, the auto loop (`test_merge_auto.py`), CLI with a shim for the todo CLI, wiring, contract;
`tests/http/test_http_merge.py`; `tests/errors/test_loop_merged.py` (a merged error ticket).

## Lane and priority of a merged card (T2592)

A merged card (umbrella children `## kuhyx/<repo> (<key>)`, same-repo members `### <id>`) takes the best lane of
its open members (`repotask/lane.py`; all members when every one is done). An umbrella of only other apps' error
tickets ("Fix perf.slow slow wait across apps") is lane `app`: priority `low` on the card, the picker and the Start
confirm, idle-board starts only, Sonnet. One kuhy member keeps the whole card in kuhy's lane at its note's priority.
