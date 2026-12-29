# The page opens within 1 s, and a message is never lost (kuhy, 2026-12-23)

kuhy: "Loading should always take no longer than 1 second at most, both when loading a specific card and
todoImplementer itself", and after a refused send: "the prompt should stay drafted even when everything fails so I
can revisit it, same with images".

Before: each restart read 5.5 GB of finished streams again for `/api/usage` (4 minutes of one full core), and the
page stayed on its loader. Warm, a page took 1.3 to 1.5 s and a card link 2.1 to 2.4 s.

## How it stays fast

- **The port opens first** (`http/late.py`, `Late`). The backend loads on a thread; polled pages answer with the
  last run's body meanwhile. `/version` waits for the backend, so `deploy.sh` still means "ready".
- **A slow build never holds a page** (`http/kept.py`, `Kept`). Board, usage and sessions build one at a time; after
  0.15 s the caller gets the last answer. After a click it waits up to 0.8 s for a build that saw the click. The last
  bodies are kept in `<run root>/kept/`.
- **Finished work is read once.** The usage fold keeps its result per stream on disk (`usage/events.py`), closed notes
  are kept in `kept/closed-notes.json` (`service/closed.py`), and the board peeks at a `state.json` only when it changed.
- **Static files answer 304** to a browser that has them (`http/static.py`, ETag).
- **The page reads ahead.** A script in `app/web/index.html` fetches the board, and for `#task=<id>` the card and its
  transcript, while the engine loads; `app/lib/sync/early_client.dart` hands each answer over once. A card opened by
  its link shows without the sheet's 250 ms slide.
- **Nothing is drawn twice.** The first picture is the board, or the card a link names with its session read, not a loader,
  the board and an empty card before it (`app/lib/ui/board/first_picture.dart`). After 0.4 s without it the loader shows.

## Each wait shows its steps

kuhy wants a bar with steps and the time (2026-12-24).

- `LoadProgress` draws the bar and the text.
  `LoadRing` draws it as a ring in a button.
- A page does its work in `LoadSteps.run`.
  `LoadSteps` holds the steps of one wait.
- The code marks a step when it runs.
  The code does not guess a step from the time.
- A call to the PC has `6` steps.
  A read has `5` steps.
  A call to the PC page has `4` steps.
- Each part of a big file moves the bar too.
- A page first adds its next calls with `LoadSteps.more`.
  So the bar keeps its place.
- `LoadSteps.aside` runs work that no one waits for.
  The bar skips that work.
- A Claude turn has no known end.
  So its line shows the step, the tool and the time, but no bar.
- `app/web/index.html` shows the same bar before the app runs.
  The page draws the bar after `0.4 s`.
  A page with a first view draws it after `1 s`.
- The step that runs shows its own time next to its words.
- `Sending the request` says what it waits for.
  It names the line, the file on its way, or the first word back.
- A tap on the bar shows the live log.
  `load_log.dart` lists each step and its time.
  It also shows the time that step takes most days.
- `StepTimes` keeps the last `20` times of each step on the phone.
  A slow step takes more than `5 s`.
  It must also take three times as long as most days.
- A slow step shows `Retry` and `Cancel` while the request goes out.
- `sendTries` sends a request again after `8 s` with no move.
  The new try has the same name, so the PC runs it once.
- The PC logs each request that took more than `5 s` to get there.
  You can find `from the phone to the database` in the log.
- `load_progress_test.dart` stops a page that draws its own ring or bar.

## The page holds a first view

The server sends the first `14 KB` at once.
The browser gets the rest in a next step.
The app needs `2.5 MB`.
So `http/still.py` draws the board in the page.
`http/still_sessions.py` draws the list for `/sessions`.
You see your cards before the app loads.

- The page and the view need less than `14 KB`. The bare page takes `3.5 KB`.
- The view drops cards until it fits `BUDGET`.
- The view must match the app.
  A change to `card_tile.dart`, `board_view.dart` or `fit_grid.dart` needs a change to `still.py`.
  A change to `session_tile.dart` or `sessions_toolbar.dart` needs a change to `still_sessions.py`.
- Both show four lists side by side from `900 px`.
  `board_columns.dart` holds this width in `kAllColumns`, and `stillart.py` holds it in three spots.
- An empty list takes just `40 px` (kuhy, 2026-12-29).
  It shows a small mark and a `0`.
  The full lists share its room.
  `board_header.dart` holds this width in `kStrip`, and `stillart.py` holds it in the `.z` look.
- `started` sets the place of each card in the `running` list.
  So a card keeps its place when its session writes.
- `stillart.py` holds the marks and the looks for both views.
  The view takes the light or the dark look from your PC.
- The browser works out the age of a session.
  So an old view still shows the right age.
- `Kept.glance()` gives the last board or list and starts a new build.
- The first frame of the app hides the view.
- `main.dart` holds that frame for `3 s` at most.
  The page gets the board or the list by then.
- Flutter sends `flutter-first-frame` for a held frame too.
  So the page also needs `todoimplHeld` to end.
  The page had an empty screen for `0.4 s` before this fix.
- `/sessions` gets just its own list, not the board.
- A link to a card or a session hides the view at once.

## The page loads each file once

kuhy wants to see the size, the speed and the rest of a load (2026-12-24).
He wants the app to load the least it needs first.

| What the browser gets | Before | Now |
| --- | --- | --- |
| The first load | `2.67 MB` | `2.5 MB` |
| The next load | a check of each file | no file |
| The first load of a new build | `868 KB` | `1` to `227 KB`, and `90 KB` more for new icons |

- `scripts/pack_page.py` packs each big file as `br` and `zstd`.
- `scripts/release_page.py` keeps the last `8` builds of the app in `app/build/apps/<hash>/`.
- `http/static.py` serves them as `/app-<hash>/`, `/assets-<hash>/` and `/engine-<hash>/`.
  A new file gets a new name.
  So the browser keeps each file for good.
- If the browser has an old script, the server sends just the new parts.
  `RFC 9842` tells how the browser asks for them.
  Chrome does this on `https`.
- A browser with no such skill gets the whole script.
- If the browser has just the old app, the page waits `1.5 s`.
  Then the page starts the old app and gets the new one.
  The page loads the new app when you do not type.
  A sheet on the page stops this too.
- If the page is up, it gets the files of a new build first.
  Then the page loads the new build (`shell/page_frame.dart`).
- `app/web/index.html` counts each part of a file.
  `X-Size` gives the full size of the file.
  The page takes the speed from the last `3 s`.
- `canvaskit.wasm` takes `1.55 MB` of the first load.
  Flutter needs this file.

## The server sends less and holds less

| What | Before | Now |
| --- | --- | --- |
| The same board, read again | `225 KB` | `0` |
| The session list with one new line | `489 KB` | `0.6 KB` |
| RAM of the server | `590 MB` | `170 MB` |

- Each board the server sends has a tag (`http/pack.py`).
- If your page has that tag, the server sends `304`.
- The server holds a board read until the board has news.
- Chrome keeps the last board, so the server sends just the new parts.
- The scan skips a folder with no new file (`sessions/scan.py`).
- The server gives RAM back (`memory.py`).

## How a message survives

- The boxes of a card, a session and a new session save each change (`DraftKeeper.message` in
  `app/lib/ui/board/new_task_draft.dart`). Only an accepted send or an emptied box clears the draft; a refused send, a
  closed sheet, a reload and a restart do not. Each card and session has its own.
- The editor of a card's part keeps its title and text the same way (`app/lib/ui/board/part_draft.dart`), and opens a
  draft also when the PC does not answer. Its cancel drops the draft; a part changed since the draft was begun says so.
- Images: files on the phone, the browser's Cache storage on the PC page (`draft_images_web.dart`). The preferences
  hold about 5 MB, too little for a few screenshots. A store that fails says so in the console.
- The CSRF token is kept in `<run root>/kept/csrf-token` (mode 0600, `http/auth.py`). One token per start refused an
  open page with "bad token" after every deploy.

The text of a part edit (`part_edit.dart`) is not kept: it stays in the open sheet only.

## Statistics (kuhy, 2026-12-24: "it should take no longer than 1 second")

Before: `/api/tokens/items` parsed 5.5 GB of streams on every request (over 100 s), nothing was kept on the PC or
the phone, and each tap showed a spinner for a full build plus the relay round trip.

- **Streams are read once** (`tokens/stream_cache.py`, `kept/streams.json`): only appended bytes are parsed.
- **Answers are kept on the PC** (`http/tokens_kept.py`) for the index, items, A/B and panels, unfiltered ones also
  in `kept/tokens/`. An answer is served while the store has not moved and it is under 60 s old; else it is
  rebuilt, and after 0.2 s the old one goes out. Bodies carry `as_of` and `stale`. Nothing is rebuilt unasked;
  a start builds only the tabs' answers that were never saved (`warm`).
- **The phone keeps each tab's answer** (`app/lib/sync/usage_relay.dart`, unfiltered only; over 300,000 characters,
  50 rows a table) and draws it first (`ui/usage/phases.dart`). With nothing kept, sessions and anomalies ask for
  50 rows first. `ui/usage/freshness.dart` shows a bar while reading, the age of an old copy and a failed refresh;
  a `stale` answer is asked for once more after 8 s.
