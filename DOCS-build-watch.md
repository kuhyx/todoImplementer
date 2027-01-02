# A Dart program reads the state of each build

The program `watch_builds` does this job from 2027-01-02 on.
The folder `packages/board/lib/src/watch/` holds its code.
`server/todoimpl/runner/watchprogram.py` starts it with the server.
`keeper.py` starts the program again when it ends.

## The program does this each 2 seconds

- `watcher.dart` finds each build that holds a slot.
- `meter.dart` counts its time and its waits.
- `halves.dart` gives each build one half of the PC.
- `company.dart` tells how big the group of builds can be.
- `behind.dart` makes other work wait for the builds.
- `disk_share.dart` keeps the disk free for the builds.
- `strays.dart` stops a browser that a test left.
- `heavy.dart` writes down a slow build.

## The program cleans up each 5 minutes

- The disk can hold the folder of a dead test run.
- `leftovers.dart` drops this folder after 15 minutes.
- It keeps the folder of a run that still works.
- It drops each folder after 6 hours.

## The program takes the slot of a dead build

- It takes the slot after 2 minutes with no work.
- It does not stop the tool.
- It prints one line for the card.
- The server shows this line on the card.

## The server starts and stops the program

- The server holds a pipe to the program.
- The program needs this pipe and stops without it.
- A new build makes the old program stop. Then the server starts the new one.
- `watch-builds.lock` lets just one program run.

## The Python code can do the job

- It does the job when the server finds no program.
- It does the job when the program fails 3 times.
- A new build of the program takes the job back.

## kuhy can run the old code

kuhy can make the file `~/.config/todoimplementer/python_side`.
Then he starts the server again. The server runs the Python code.
We drop the Python code after 2027-01-23.

## The log shows each change

`journalctl --user -u todoimplementer` shows the log.
Each line of the program has the word `watch_builds`.
