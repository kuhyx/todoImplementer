# Relay contract: the app <-> the PC worker over Firebase RTDB

How the native app (`DOCS-native-app.md`) talks to the server without HTTP. The transport code is the shared
package `~/src/utils/rtdb_relay/` (API: its `README.md`); this file fixes what todoImplementer puts on it.
Schemas: `contracts/relay-request.schema.json`, `relay-result.schema.json`, `relay-nodes.schema.json`.
The pattern is the tutor's (`~/src/tutor/DOCS-contract.md` sections 3-5 and 12); where this file is silent, the
tutor's rules apply.

## Running it (code: `server/todoimpl/relay/`)

The HTTP server starts the Dart program `relay_worker`.
`DOCS-relay-worker.md` shows how it does this.
Without this program it runs `worker.py` in a thread.
It starts one of them only when it finds `TODOIMPL_RELAY=1`.
No test sets this value. `todoimplementer.service` sets it.
The program needs three files:

- `~/.config/crdt-sync/firebase.json`
- `~/.config/todoImplementer/firebase_auth.json`
- `~/.config/crdt-sync/password`

This command of `crdt-sync` makes the second file:
`python3 -m tool.seed_session --client-id ... --client-secret ... --app todoImplementer`

If one file is not there, the board shows the cause (`alert` kind `relay`).
The program waits 5 seconds and tries again.
Then it waits 15 seconds. After that it waits one minute each time.

`publisher.py` reads each node again and again:

| Node | A phone asked in the last 10 minutes | No phone asked |
|---|---|---|
| `board` | 1 s | 4 s |
| `sessions` | 5 s | 600 s |
| `usage`, `merges` | 10 s | 600 s |

The app sends `snapshot_refresh` when it starts.
This makes `publisher.py` read all four nodes at once.
It writes a node only when the node is new.
The app reads the `sessions` node just while the `Sessions` tab shows.
`pinger.py` gets each new board from `Publisher(on_board=...)`.
The app tests a message with `notify_test`.

Live checks of a slot build (`phone_deploy.sh --slot`, `SYNC_NAMESPACE=sandbox/slotN`) run a scratch server with
`TODOIMPL_RELAY_NAMESPACE=sandbox/slotN` (anything else outside `sandbox/<lowercase>` is refused): every path, the
key header included, lives under that namespace, and the AAD stays the plain layout root, as the app's. Without
it the worker unlocked with the production header (rtdb_relay's `unlock` reads through `rtdb.at("")`) and dropped
every slot request as undecryptable (T2354). The e2e world's server env points `TODOIMPL_TODO_NOTE` at a recording
shim, so a repo-less task never reaches the real todo app (T2355).

## Layout (root `todoimpl/v1-e2e`)

| Node | Writer | Content |
|---|---|---|
| `meta` (clear) | worker | `{min_client, schema: 1}` |
| `e2e` (clear) | worker, once | the sealing header (salt, cost, check MAC), as the tutor's `tutor/e2e` |
| `rev` (clear) | worker | `{board, usage, sessions, merges}`: one count for each node |
| `rev/from/{name}` (clear) | worker | the oldest `rev` that still has a `delta` |
| `pack/{name}` | worker | `{rev, id, z}`: the body of `GET /api/{name}` at `rev`; `z` = base64 of its deflated `JSON` |
| `delta/{name}/r{rev, 9 digits}` | worker | `{id, was, z}`: what `rev` changed, from value `was` to value `id` (`relay/treediff.py`) |
| `presence/workers/{dev}` | worker | heartbeat every 30 s, with `version` and `build` (replaces `GET /version`) |
| `presence/clients/{dev}` | app | platform, app version, build number, `seen`, `notify` (his notes are on) |
| `requests/{rid}/req` | app | a request (`relay-request.schema.json`) |
| `requests/{rid}/claim` (clear) | worker | lease, attempt and phase, as the tutor |
| `requests/{rid}/result` | worker | the answer (`relay-result.schema.json`) |

A sweep drops each `requests/` rid that is a day old (`relay/sweep.py`).
It drops a done rid once that rid is an hour old.
The board runs the sweep at start, then runs it each ten minutes.
The board runs the first sweep, then it starts the stream on `requests/`.
On 2026-12-16 the node held 19,492 rids, since no code dropped them.
The huge node broke the stream, so the phone got no card text.
In use, the phone sent 410 asks in one hour.

The PC writes a node and the app reads it: see `DOCS-native-app-relay-publish.md`.
`DOCS-native-app-relay-phone.md` tells what the phone keeps and how it saves its charge.

## Sealing

Every unit is `{"_e2e": <blob>, <clear keys>}`: crdt-sync's `E2eCipher` (XChaCha20-Poly1305) over the unit's
JSON, key = Argon2id of the shared crdt-sync password, AAD = the unit's full path. A blob cannot be moved to
another path or rid. Clear: `meta`, `e2e`, `rev`, `requests/*/claim`, `created` in `req`, `at` in `result`,
`beat` in worker presence, `seen` in client presence. Units: everything else. Unlike the tutor, **no legacy
plaintext unit is accepted anywhere**: this root never had one. RTDB stores no empty object, so a `req` whose `body`
(or `args`) was `{}` arrives without it; the worker reads
the missing key as `{}` (and for the `mark` of a `session_mark`, as an unmark). For the same reason a result or snap node arrives without its
`null` values and empty lists and objects; the app reads a missing key as that empty value.

## Kinds

Write kinds (lane `act`, one at a time, in key order). Every POST route has one, except `POST /api/pair`, which
belongs to the browser device gate and goes away with it.

| Kind | HTTP route | Body |
|---|---|---|
| `task_start` ... `task_done_manually` (12) | `POST /api/task/<card>/<action>`, action in `bodies.ACTIONS` | `{card, args}`; args = `requests.schema.json#/$defs/<action>` |
| `ask_answer` ... `ask_reject` (6) | `POST /api/task/<card>/ask/<verb>` | `{card, args}`; args = `requests.schema.json#/$defs/ask_<verb>` |
| `task_part_edit` | `POST /api/task/<card>/part-edit` (856c0f0a) | `{card, args}`; args = `$defs/part_edit` `{part, title, body}` |
| `new_task` | `POST /api/new-task` | `{args}`; args = `$defs/new_task` (body cap stays `newtask.MAX_BODY`) |

`task_send` also gets `newtask.MAX_BODY` (40 MB), since its `images` may carry inline bytes ("Images" below).
| `credits_fallback` | `POST /api/settings/credits-fallback` | `{args}`; args = `$defs/credits_fallback` |
| `run_override` | `POST /api/settings/run-override` | `{args}`; args = `$defs/run_override` (no `hours`: no end) |
| `merge_merge`, `merge_dismiss` | `POST /api/merge/<group>/<merge or dismiss>` | `{group, args: {}}` |
| `session_resume`, `session_mark`, `session_delete`, `session_handoff` | `POST /api/sessions/<verb>` | `{args}`; args = `sessions.schema.json#/$defs/<verb>_body` |
| `note_set` | `POST /api/notes/set` | `{args}`; args = `notes.schema.json#/$defs/set_body` (`DOCS-notes-page.md`) |

The twelve task actions: `start`, `spec-answers`, `spec-ok`, `send`, `ship`, `close`, `cancel`, `lesson-approve`,
`go`, `rerun`, `wont`, `done-manually` (kind = `task_` + the action with `-` turned to `_`). `new_task` then starts the card, as the route does.
Since T2060 no card offers `ship` (a green card ships itself), so that kind answers `disabled`. The `close` click went with auto close (2026-12-14).

The app reads these kinds (lane `read`, up to 4 at once).
No node holds these `GET` routes:

| Kind | HTTP route | Body | Result `data` |
|---|---|---|---|
| `task_detail` | `GET /api/task/<card>` (`?diff=0`) | `{card, diff?: false}`: the app asks for no diff | `task.schema.json` |
| `task_issues` | `GET /api/task/<card>/issues` | `{card}` | the route's body |
| `task_shot` | `GET /api/task/<card>/shot/<name>` | `{card, name}` | `{png_b64}`, at most 4 MB of PNG |
| `umbrella`, `umbrella_log` | `GET /api/umbrella/<card>[/log/<log>]` | `{card}`, `{card, log}` | `umbrella.schema.json` |
| `notes` | `GET /api/notes?since=<stamp>` | `{since}` | `notes.schema.json` (`DOCS-notes-page.md`) |
| `tokens` | `GET /api/tokens[<path>]?<query>` | `{path, query}` | the tokens router's body |
| `image_upload` | none (stages like `POST /api/upload`) | `{data_b64, name?}` (`name`: any file that is no image) | `{upload: {id, name, size}}`; 40 MB req cap |
| `snapshot_refresh` | `GET /api/board`, `/api/usage`, `/api/sessions`, `/api/merges` | `{}` | `{}`; nodes republished |
| `notify_test` | none | `{}` | `{}`; sends one ping to the asking device |

`GET /version` is covered by `presence/workers/{dev}`; static files are not needed (the app bundles its UI).

A watch lasts 120 s; the app renews it every 60 s while the drawer is open and sends `{card: null}` on close.

## Images (`[Image #N]`, T2320-T2322)

Send to Claude and New task take numbered images through one shape: `images` = `requests.schema.json#/$defs/image_refs`,
any number of `image_ref` items (1000 as a sanity bound; the bytes are capped, `uploads.MAX_TASK`; kuhy 2026-11-21,
T2426), item N being `[Image #N]` in the text. An item is `{upload: <id>}` or `{data_b64}` (inline bytes, 6 MB
decoded). The page posts `/api/upload` first; the app sends each image alone as the relay kind `image_upload`
`{data_b64}` (answered by the worker: staged like `/api/upload`, result `{upload: {id, name, size}}`), then
`task_send` / `new_task` with `{upload: <id>}` items. A refused upload stops the send; a retry sends only the
images that did not go up. The server reads the type
from the first bytes (png, jpeg, webp, gif) and refuses anything else with the item's number
(`newtask/noteimages.py`). Send copies each image to `<run>/inbox/<ms>-<N>.<ext>` and appends to the note
`(runner) kuhy attached images; open each with the Read tool:` plus one `[Image #N] = <absolute path>` line each; the
run dir is a turn `--add-dir`. Turns are `claude -p <text>`, so the images reach the session as paths for its Read
tool, not as image blocks. A refused send keeps the staged uploads, so a retry sends the same ids. New task writes
image N as `<n>.<ext>` in the dufs folder under a `[Image #N]` line above its `![](…)` link; the prompt turns the
link into the local path.
The app (T2330-T2336) offers gallery, camera and keyboard paste in both note boxes and the New task details as `#N`
chips; the phone re-encodes picks to 1600 px JPEG, and `image_attach.dart` shrinks anything else to fit. Because the
relay seals each `req` into one RTDB string (10 MB cap, about 16/9 of the bytes after two base64 passes), one image
may be 4.5 MB; there is no count cap; a refusal shows as a red glyph.
Any file goes too (kuhy, 2026-12-22: "attach anything not only images ... files, pdfs, documents, binaries
whatever"): an item that is no image is `[File #N]` in the same numbering, a staged one up to 100 MB (the page's
picker has no type filter; file chips show the name), an inline one as `{data_b64, name}` (the app's Files button,
`file_selector`, 4.5 MB). The inbox copy keeps the name's extension, the note's legend reads `kuhy attached files:`
with `[File #N] = <path>` lines, and New task links it as `[File #N]` above `[<n>.<ext>](…)`.

The `Camera` button starts `com.kuhy.camera` (`Camera.kt`).
The app must give that name.
The phone takes `Google Camera` when the app gives no name.
Kuhy keeps that one off.

## Results and errors

A result is `{ok: true, at, kind, data}`; `data` is the JSON body the HTTP route answers with on 200, without its
`ok` key (a PNG is `{png_b64}`, a text body `{text}`). A refusal is `{ok: false, at, kind, code, error, retry}`. The HTTP codes keep their meaning (`disabled` carries the action's
reason). Relay-only codes: `unknown_kind`, `unsealed`, `expired`, `rate_limited`, `too_large`, `stale_client`,
`gave_up`. The app draws each code as a glyph (textgate); `error` is for the log and the copy-errors action.

The app sends `z: 1` with each request.
The PC then packs what a read gives back.
It sends `z` in place of `data` (`packs.answer`).
A big card then takes four times less data.
The PC never packs what a click gives back.
An old app sends no `z` and gets `data`.
An old PC says no to `z`.
The PC must get this code before the app does.

## Guards (done criteria D5)

The relay is a second way to start Claude sessions that push code, so it gets its own guards. Each one has a test
that fails without it.

1. **Allowlist.** A `kind` outside `relay-request.schema.json#/$defs/kind` gets `unknown_kind`; no backend method
   runs. The dispatcher is a table keyed by kind; there is no `getattr` on a name from the request.
2. **Schema first.** The whole opened `req` is validated against `relay-request.schema.json` (which pins each
   kind's args to the HTTP body schema) before dispatch. Failing: `bad_request`, nothing runs.
3. **Sealed only.** A `req` without `_e2e`, or whose blob does not open with the key and its own path as AAD, gets
   `unsealed` (written sealed) and is never dispatched. No plaintext fallback.
4. **Same rules as a click.** Write kinds go through the same dispatcher as the HTTP routes: the card must offer the
   action and it must be enabled, an `auto_ship` option (if offered) must be enabled, ids must match `CARD_ID`, shot names `SHOT_NAME`.
   A test runs every kind through both transports against one fake backend and compares the replies.
5. **Once per rid.** The done-log answers a replayed rid from its record; `sent_at` older than 24 h is `expired`.
   Write-kind results also go to `<run root>/relay/done.jsonl` (fsynced before the result PUT) and stay 30 days, so a restart
   never runs a click twice, and neither does the phone's outbox: a queued `new_task`/`task_send` keeps the rid of its
   first try (`id` in the outbox entry, also in `backup.json`; an entry from before ids gets one when first sent) and
   every resend, with a fresh `sent_at`, is answered from the done-log with the original result (kuhy, C8); every 60 s the worker dispatches `requests/` again, so a refused result PUT is
   written again (T2610, T2611).
6. **Rate cap.** More than 30 write requests in a minute: `rate_limited` until the minute passes.
7. **Size caps.** `req` over 256 KB (over `newtask.MAX_BODY` for `new_task` and `task_send`) is `bad_request`; results over 4 MB are
   `too_large`.
   - A node (`board`, `sessions`) has its own cap: `MAX_NODE` in `relay/bridge.py`.
   - The PC packs each node.
   - The board shows a note when a node fails for a minute (`STUCK`).
   - The phone keeps its old copy then.
8. **Fail closed.** No password, wrong password or no Firebase session: the worker writes nothing and serves no
   request; the HTTP board keeps working; the board's `alert` names the cause.

Caveat: the RTDB rules give the whole database to one Google uid, not to this app. Any of kuhy's crdt-sync apps
holding that uid's refresh token can write under `todoimpl/`. Only a holder of the crdt-sync password can write a
request that opens, so the password is the gate; it lives in `~/.config/crdt-sync/password` (0600) and the phone's
keystore, never in a repo.

`DOCS-native-app-relay-wake.md` tells how the phone gets its notes.
