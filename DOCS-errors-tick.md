# A Dart program keeps each `ticket`

The program `errors_tick` does this job from 2027-01-02 on.
The folder `packages/board/lib/src/errors/` holds its code.
The server starts it each minute with `server/todoimpl/errors/program.py`.

## Each file does one job

- `sources.dart` reads each file in `~/.local/state/app-errors/`.
- `tracker.dart` makes each `ticket`.
- `auto_note.dart` writes the note.
- `ticket_text.dart` writes the text for the session.
- `archived.dart` asks GitHub for the dead repos.
- The server writes `user-first.json` and starts a card.

## One note holds each `ticket`

- The file `auto-note.json` has its name.
- The note has the first line of each `ticket`.
- The file `auto-tickets/LABEL.md` has the full text.
- The program writes a new count just in this file.
- The app takes `15 KB` for each note.
- The program keeps a `ticket` back when the note is full.
- kuhy can drop a `ticket`. The program makes it again after two runs.
- The program makes no `ticket` when the app is down.
- A dead repo gets no `ticket`.
- `archived-repos.json` keeps the words of GitHub for 6 hours.

## Two locks guard the files

- The program takes `app-errors.lock` when it writes `app-errors.json`.
- The server takes this lock too.
- `app-errors-tick.lock` lets just one program run.

## kuhy can run the old code

kuhy can make the file `~/.config/todoimplementer/python_side`.
Then the server runs the Python code.
We drop the Python code after 2027-01-23.

## The log shows each change

`journalctl --user -u todoimplementer` shows the log.
Each line of the program has the word `errors`.
