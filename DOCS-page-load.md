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
