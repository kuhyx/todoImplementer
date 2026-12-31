# The app shows each note on one page

kuhy chose this page on 2026-12-31.
The board took the place of his Todo app.
The board shows just the notes that still wait for work.
He reads his old notes too.
So this page shows each note, done or not.

The todo server keeps them in `~/.local/share/todo-mcp/todo_notes.json`.
The code in `~/src/todo` still writes that file.

## The page lets him find and change a note

| Where | What |
|---|---|
| `/archive`, the fourth tab | the page |
| `/archive#note=<id>` | one note |
| search | each word he types, in the whole text |
| search with no such note | the names that come close (`fuzzy_search`) |
| chips | the four states |
| filter sheet | repo, rank, just his own notes |
| note sheet | text, images, what closed it |
| icons on the sheet | state, rank, copy, the note that took it in |

The page has no "+", since the board has one.
The search finds a word with a slip just in the names of notes.

## The server reads the file and the app keeps a copy

| Part | File |
|---|---|
| reads the file, sends each change to the todo server | `server/todoimpl/service/archive.py` |
| `GET /api/notes?since=`, `POST /api/notes/set` | `server/todoimpl/http/archive.py` |
| shapes | `contracts/notes.schema.json` |
| the app's copy | `app/lib/sync/archive_feed.dart` |
| the file `archive.z` on the phone | `app/lib/sync/archive_store_io.dart` |
| search and filters | `app/lib/model/archive.dart` |
| screens | `app/lib/ui/archive/` |

The server never writes the file.
The first read sends all notes in three parts.
The next read sends just what changed.
Each part has a stamp.
The app sends the stamp back and gets the next part.
The app starts each read one day before its last stamp.
The two PCs share their notes late, so this day finds them all.
The app reads the notes when he taps the tab.
With no net, the page shows the copy.
The app keeps his change in `app/lib/sync/outbox.dart` and sends it late.
The web page keeps no copy.
One note has 700,000 signs, so the sheet draws just the part he sees.
