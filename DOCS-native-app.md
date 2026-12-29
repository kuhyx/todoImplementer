# Native Flutter app

The board, the sessions page and the usage page become one Flutter app. It runs on kuhy's phone (Android) and on
the PC (Flutter web in a Chrome `--app` window). It reaches the PC through a Firebase RTDB relay, the way the tutor
app does, so it works over mobile data with no VPN and no QR scan. The wire contract is
`DOCS-native-app-relay.md`; the schemas are `contracts/relay-*.schema.json`.

Decided by kuhy on 2026-11-16 (grilling rounds Q1-Q12, then `override` on the recommended answers).

## Why

The old Astro page (gone since 639bd67e-0) worked on the phone only through the public endpoint `agents.kuhy.duckdns.org` and a paired browser
cookie (`DOCS-phone.md`). kuhy wants a real app: launcher icon, no browser bar, no pairing, notifications when a card
needs him. One Flutter codebase on both screens also ends the duplicate UI.

## Decisions

| Topic | Decision |
|---|---|
| Scope | Full rewrite of all three pages: board `/` (cards, drawer, asks, umbrella view, merges, new task, credits strip), `/sessions`, `/usage` (token panels) |
| Platforms | Android `com.kuhy.todo_implementer` on the Pixel 6a, and Flutter web on the PC in a Chrome `--app` window |
| Transport | Firebase RTDB relay, root `todoimpl/v1-e2e`, Google sign-in, one uid, E2E sealed with the shared crdt-sync password |
| Relay code | The shared package `~/src/utils/rtdb_relay/` (Python worker half, Dart client half), extracted from the tutor. Its API: `~/src/utils/rtdb_relay/README.md`. This repo only adds the todoImplementer kinds and nodes |
| Server deps | Runtime gains exact-pinned `httpx`, `crdt-sync` and `rtdb_relay` (was stdlib only) |
| `Notes` | The phone shows a note with the counts (`DOCS-native-app-relay-wake.md`) |
| `Widget` | The home screen shows what runs (`DOCS-native-app-widget.md`) |
| Icon | Shared family (skill `app-icon`): charcoal field, `#B8862E` glyph of a card with a check and a play arrow |
| Repo | Public (kuhyx/todoImplementer); release APK built and signed by kuhy's app store |
| Retirement | kuhy, 2026-12-22 (639bd67e-0: "Make the desktop and mobnile version of todo implemetner use the same codebase ... make them both use dart/flutter"): Astro `web/` is gone; the PC page below replaced it. `agents.kuhy.duckdns.org` and the device gate stay until D8's OK |

## Done criteria

Each item names the check that proves it. All run against the live server and the real phone unless marked.

- [ ] D1. With Wi-Fi off (`adb shell svc wifi disable`), the phone app shows the board, the sessions page and the
      usage page with live data. Proof: screenshots from the app's virtual display plus a new `rev/board` read.
- [ ] D2. Starting a card and shipping a card work from the phone with Wi-Fi off. Proof: the card's status moves
      on the board snapshot and in `state.json`; the ship lands its commit (the same proof as flow F5).
- [ ] D3. An action's result is visible in the app within 2 s at p90 over the relay (20 runs, timestamps from
      the app log and the worker's done-log, phone and PC clocks corrected by `skew_ms`).
- [ ] `D4` The phone shows a note in `30 s` when a card needs him.
      The phone needs no live app for that.
      A card in `auto` gets no note.
      The log of the PC and `adb shell dumpsys notification` prove it.
- [ ] D5. Every security guard in `DOCS-native-app-relay.md` ("Guards") has a test that is red without the guard.
- [ ] D6. Every page works in the PC window as well (Flutter web, same relay), checked headlessly on a second
      instance, never on kuhy's display.
- [ ] D7. Each of the five core flows of `DOCS-features.md` (F1-F5) passes through the app.
- [ ] D8. Only then: the device gate (`device_gate.py`, `pairing.py`, `devices_store.py`) and the Caddy site
      for `agents.kuhy.duckdns.org` are removed, with kuhy's OK on the Caddy change (CLAUDE.md "Ask first").

## Structure

```
app/                      Flutter project (pattern: ~/src/tutor/app)
  lib/main.dart           entry: platform seam, sign-in gate, unlock gate, shell
  lib/relay/              todoImplementer kinds on top of rtdb_relay (requests, results, error glyphs)
  lib/model/              Dart types generated from or tested against contracts/*.schema.json
  lib/board/ sessions/ usage/   one folder per page; widgets <= 250 lines per file
  lib/notify/             notes: asks for them, registers the phone, hands app-store the login
  test/                   widget + unit tests; contract tests read ../contracts and tests/fixtures
  android/                applicationId com.kuhy.todo_implementer, INTERNET in the main manifest
server/todoimpl/relay/    worker: kinds -> one dispatcher shared with the HTTP routes, snapshot publisher, pinger
contracts/relay-*.schema.json   request, result, nodes (incl. the ping)
```

The strip on the board shows two rings by the credits switch (kuhy, 2026-11-20).
One ring shows the plan window that is more full, `5 h` or `7 d`.
It reads the `usage` node.
The next ring shows how much of `cap_usd` the week's credits took.
The app paints it red at the limit.
The app paints it pale when the switch is off.
A tap lists the sums and shows when each limit starts from new (`T2348`).
It also draws the week's limit from `usage-history.json` (`21b9c44a`).
The limit probe writes one row there for each change.
A drop in the line marks a limit that starts from new too soon.
A pale line shows what the app works out from the spend.

You add a task on a page of its own (`T2349` to `T2352`):

- You first pick the repos, and the list then folds.
- With none, the app sends one note, and the PC picks the repo.
- With all, it sends one note, and the PC treats it as `all_repos`.
- With some, it sends one note for each repo.
- One text box holds the note, and its first line names it.
- One row holds the image buttons, the images and send.

### The app tells you where a task went

- A repo has one card. A new task joins that card.
- The board names the card after you send (`ui/board/new_task_door.dart`).
- The board also tells you if Claude has the task.
- You tap the button to see the card.
- A search finds the card by the name of the task.
- The card shows the count of tasks left.

### You share an image into a new task

- You can share an image or a text to the app.
- The new task page then shows it (`sync/share_in.dart`, `Share.kt`).
- The page picks the last repo you sent a task to.
- You can start to type at once.
- The page keeps a task you did not send.
- It adds the share after that task.

### The `Tasks` app shows your own work

- The `Tasks` app shows each `MANUAL WORK REQUIRED:` card you still have to do.
- It shows each such part of a card too (`sync/given_tasks.dart`; kuhy, 2026-12-29).
- You write a step as `- 10 min: what to do` in the note.
- A step takes 15 minutes at most.
- `Tasks` and the lock show the steps you have not ticked (`your_steps`; kuhy, 2026-12-29).
- A tap there brings up the card in this app.
- This app sends `Tasks` a new list just while you use it.
- The `calendar_handoff` code sends the list, as it does for `PhD` and `Finanse`.
- The lock on your PC counts the same work (kuhy, 2026-12-29).
- The lock gets the list from `scripts/manual_work.py`.
- A new PC needs the file `~/.config/universal-todo-lock/sources/todoimpl.json`.
- The file holds `{"name": "todoimpl", "command": ["~/src/todoImplementer/scripts/manual_work.py"]}`.
- The lock still shows your other tasks when the board is down.

### The week graph shows what comes next

The week graph also shows what comes next (`usage/forecast.py`; kuhy, 2026-12-24).
It learns how much each hour of the day takes.
It then adds the pace of the last hours and the sessions at work.
A red line hits the limit, and the graph shows that time.
The last button shows all weeks (`GET /api/tokens/plan-weeks`).

The shell builds a page the first time its tab is picked and keeps it from then on (`shell/shell.dart`, todo 460be3e7).
Before, each tab switch built the board again. The new board listened a second time to the usage stream the gate makes once.
That throw showed as a grey screen.
A widget that throws while it builds now shows the error glyph (`shell/error_tile.dart`): its label holds the error, and a long press copies it.
Flutter's release grey box no longer appears.

Uninstall backup (ac034412-0, kuhy 2026-12-07, Android only): the offline outbox (`local.outbox`, tasks and notes
never delivered) and the add-task draft are mirrored to `/sdcard/TodoImpl/` on every change (`sync/uninstall_backup*.dart`; a test slot built with `SYNC_NAMESPACE=sandbox/slotN` uses
its own `/sdcard/TodoImpl-slotN`, so kuhy's app never merges a slot's test tasks):
`backup.json` holds `{outbox, draft}` (outbox images stay base64 in the bodies), the draft images are
`newtask-draft/<N>.img`, each written to `.part` and renamed. Plaintext, the workout app's trade-off. It needs "All
files access" (`MANAGE_EXTERNAL_STORAGE`); while that is missing the board shows a one-tap banner ("Drafts and unsent
tasks aren't backed up: allow storage") that opens the system page and is checked again when the app comes back to the
front. It never blocks the board. Nothing is written before this install merged with the backup once, so a fresh store
never overwrites it. The merge puts the backup's queued items not already queued first, keeps the local draft when it
holds text or images (else takes the backup's), writes the result to both sides and re-emits the board; a restored queue
goes out with the next live board (a delivery killed before the queue was rewritten may send twice: accepted).
Credentials and the passphrase are the shared utils card's; the device id stays new per install.

The server keeps one dispatcher for both transports. The HTTP routes and the relay worker call the same function
for every action, so the server-computed rules (an action runs only when the card offers it enabled) hold for both.

## PC page: the same app, no relay (639bd67e-0)

The server serves `app/build/web` (Flutter web). A page it serves carries the
`todoimpl-csrf` meta, and the app then runs on `sync/http_relay.dart`: each relay kind is sent as the HTTP route it
stands for (`server/todoimpl/relay/kinds.py`; the Dart table is held equal to it by `contracts/relay-calls.json`,
read by a test on each side), so no Google sign-in, no key and no round trip through Firebase. The phone keeps RTDB.
Everything above `BoardRelay`, `SessionsFeed` and `UsageRelay` is one codebase.

Steps, in order (tick when committed):

- [x] a. `http_relay.dart`, `page_env*.dart` (reads the metas), `AppServices.page`, the gate skipped, URL path and
      `#task=` / `#umbrella=` open the right page, reload on a new `/version` (never while he types)
- [x] b. Server: `DEFAULT_DIST`, page fallback for `/sessions /usage /issues /gateway`, immutable rules, deploy, gate, CI
- [x] c. Pages only Astro had: umbrella tracking view, `/issues`, `/gateway`, no-limit and free strips; paste an image
- [x] d. `web/` removed, docs and `make` targets with it

The browser's address names what the page shows (`sync/page_address.dart`; kuhy, 2026-12-23: "we lost the full path to
notes in url"):

| Address | Shows |
|---|---|
| `/`, `/sessions`, `/usage` | the tab |
| `/#task=<id>` | that card's sheet |
| `/sessions#session=<id>` | that session's sheet |
| `/#umbrella=<id>`, `/issues#task=<id>`, `/gateway` | the page over the shell |

- A route gets its address from the name in its `RouteSettings`. `PageAddress` watches the navigator and writes the
  address of the topmost named route. A new page over the shell needs only a name.
- Reload keeps what is open. Back closes it, Forward opens it again. Closing by hand replaces the address, and the next
  card takes that history entry over, so entries do not pile up.
- Flutter's own URL handling is off (`ui_web.urlStrategy = null`): it wrote `/` over the hash.
- A link to a card the board does not have says so in words. So does every refusal: `failureNote` in
  `ui/board/glyphs.dart`, never a glyph alone.
- Check it live with `tests/e2e/address_check.py <sandbox url> <output dir>`.

## Tests

- Server: pytest at 100 % line and branch as today. The relay worker runs against a fake RTDB (no network) and,
  in the e2e step, a local RTDB emulator. Never the production database.
- Differential: every write kind goes through the HTTP route and through the relay against the same fake backend;
  the replies must match (skill `property-and-differential-tests`).
- App: `very_good_analysis`, 100 % coverage, widget tests with a fake relay. The Pixel 6a inset test of skill
  `build-mobile-app` R7 on every page (physical size 1080x2400, ratio 2.625, padding top 132 / bottom 63, keyboard
  variant), every page fits one screen with no vertical scroll except list-shaped ones.
- Device: emulator first (`~/.claude/scripts/emulator_run.sh`), then the Pixel through `phone_deploy.sh` with a
  `--release` build. The Wi-Fi-off check of D1 is the gate.
- The emulator image has no Google sign-in. `app/demo/emulator_main.dart` is the real app signed in with the PC's
  stored Firebase session instead. Build it with `--target demo/emulator_main.dart`,
  `--dart-define=EMU_REFRESH_TOKEN=<refresh_token of ~/.config/todoImplementer/firebase_auth.json>` and
  `--dart-define=SYNC_NAMESPACE=sandbox/<slot>`, and serve a sandbox relay on that namespace. It lives outside
  `lib/`, so no release build contains it. Delete the APK afterwards, because it carries the token. To cut one
  app off the network, run `cmd connectivity set-chain3-enabled true` first, or
  `set-package-networking-enabled false <pkg>` has no effect.

## Implementation parts

Each part is one session or one subagent; later parts read this file and the relay doc only.

| Part | Content | Depends on |
|---|---|---|
| P1 | `rtdb_relay` package in utils, tutor switched to it, wire format unchanged | none (in progress) |
| P2 | Server relay worker: dispatcher refactor, kinds, guards, snapshot publisher, presence, live mirror | P1, this spec |
| P3 | App scaffold: package, icon, focus-owner whitelist, OAuth client for (package, SHA-1), CI release APK, sign-in + unlock | P1 |
| P4 | Board page: columns, cards, drawer, asks, spec answers, send, umbrella view, merges, new task, credits strip | P2, P3 |
| P5 | Sessions page and usage page (token panels) | P2, P3 |
| P6 | Notes: pinger, app receiver, channel, badge | P2, P3 |
| P7 | Desktop: Flutter web build served by the server, Chrome `--app` launcher, then retirement (D8) | P4, P5 |

## Open items

- The RTDB rules allow the whole tree to the one uid; any crdt-sync app of kuhy's with a token can write requests.
  The E2E key is the real gate for writes (`DOCS-native-app-relay.md`, "Guards").
