# This page shows how a build gets the disk and the RAM

`DOCS-turns-builds-speed.md` shows the other ways a build gets fast.

## `diskshare.py` keeps the disk free for builds

- In a Claude session, `grep` has `15` threads.
- One card read all `26 GB` of session logs.
- That took `2 GB` to `3 GB` each second.
- A build read `4 KB` in `4 ms` to `10 ms` then.
- With no `grep`, it takes `0.1 ms` to `0.3 ms`.
- That build took `69 s`, and the others took `50 s`.
- We tried `ionice`, and it changed nothing.
- Now the board lets each card read `400 MB` each second.
- A build then reads `4 KB` in `0.5 ms` to `1 ms`.
- We timed one app build next to a long `grep`.
- With no limit, the build took `89 s` to `98 s`.
- With the limit, the build took `53 s` to `55 s`.
- With no `grep`, the build took `50 s` to `55 s`.
- We timed this on 2026-12-27.
- `find` reads a lot of small files.
- It made `17000` reads each second.
- A build then read `4 KB` in `1.6 ms` to `2.5 ms`.
- So a card gets `10000` reads each second at most.
- A build then reads `4 KB` in `0.6 ms`.
- A card with a live build has no limit.
- One card can build and run `find` at once.
- Then the board moves `find` to the group `todoimpl-walks`.
- That group always has the limit.
- Each search in the group shares the limit.
- The board checks each `4 s` what a program read.
- Two checks in a row must show `4 MB` a second.
- Then the board moves the program.
- When a build ends, its shell gets all its reads.
- So the board does not trust one check.
- The board does not move a build or `claude`.
- The board limits no writes.
- A slow write can stop the disk for all programs.
- The board writes the limit to `io.max`.
- It checks this each `2 s`.
- `systemd` drops the limit until the next boot.
- After that, `50-oom.conf` sets it too.
- The PC keeps the files that `grep` reads in RAM.
- They filled the `18 GB` that all cards share.
- The builds then had to swap.
- Now all cards leave `4 GB` of that free.
- With less than that free, the board drops old files.
- It takes them from the card with the most files.
- It leaves each card `1 GB` of files.
- It skips a card with a live build.
- The search groups get no more than `1 GB` each.
- The board once dropped files with RAM still free.
- Then each build read its own tools from the disk again.
- One app build took `72 s` to `140 s` that way.
- With its tools in RAM, it takes `14 s` to `30 s`.
- A program can keep a file in RAM with `mmap`.
- The board does not count that file.
- The board once dropped a mapped model of `3.3 GB`.
- Its server then read it again and again.
- The board checks all this each `2 s`.

## `search.py` keeps a search off the whole disk

- Cards ran `find` or `grep` on the full PC `240` times in two days.
- Such a search reads a big folder, like `~/src`.
- One `find /` read `22 GB` in `26` minutes.
- A build then read `4 KB` in `2.4 ms`, not in `0.3 ms`.
- Now the shell of a card calls `search.py` for such a search.
- `search.sh` adds `find`, `grep` and `timeout` to that shell.
- The board loads this file in the shell of each card.
- The board also puts its own `find` in `shims`.
- `search.py` skips `node_modules`, `.git`, `build` and each cache.
- It also skips `~/data/claude-scratch`, with its `148000` folders.
- You can find the full list in `JUNK`.
- It does not skip a name that the command asks for.
- So `find / -name '*.apk'` reads `build` too.
- `search.py` tells the card what it skips.
- A command can hide its errors with `2>/dev/null`.
- Then `search.py` writes the note where the card can read it.
- The board lets the PC run two of them at once.
- The next search has to wait, but only for `40 s`.
- The board puts each of them in the group `todoimpl-search`.
- That group reads `50 MB` each second at most.
- It makes `2000` reads each second at most.
- The disk serves all the other groups first.
- `diskshare.py` sets these limits.
- `search.py` does not change a search of one repo.
- You also start some `claude` sessions by hand.
- Their shell does not load `search.sh`.
- `walks.py` moves a fast search of theirs to the same group.
- So it gets the same limit, but it skips no folder.
- The board does not move your own `find`.
- `search.py` skips no folder for a `find` with `-delete`.
- The Dart program `wide_search` does the same work.
- You can find it in `packages/session_tools`.
- The board runs `search.py` when it finds no Dart build.

## `buildlock_ram.sh` keeps test files off the drive

- `flutter test` builds one big file for each test file.
- That file takes `154 MB`, and `flutter` soon drops it.
- A run of `91` test files wrote `14 GB` to `17 GB` in `25 s`.
- `7` such runs in half an hour made the drive slow.
- It then wrote `50 MB` each second, and all builds had to wait.
- Now such a run gets its own `TMPDIR` in `/dev/shm`.
- The PC keeps that folder in RAM.
- `8` test files wrote `1229 MB` to the drive before.
- They now write `121 MB`.
- The run takes `0.5 GB` of RAM for this.
- The run needs `6 GB` of free RAM for this.
- With less, it keeps its files on the disk.
- `capped.sh` gives a run `2 GB`, and the folder takes part of it.
- Such runs wrote `1.1 TB` in one day, and the disk got hot.
- Now `capped.sh` runs use the folder in RAM too.
- A run of one test file needs `1.9 GB` free there.
- A run of more files then does `2` at a time, not `4`.
- `34` files wrote `530 MB` this way, not `5.3 GB`.
- The run took the same time.
- A run with less RAM keeps its files on the disk.
- The mode with one build for all files does not need this.
- The lock drops the folder when the run ends.
- `leftovers.dart` drops the folder of a killed run.

## A hot disk gets less work

- A hot disk takes more time for its work.
- A write took `4 ms` at `68 °C` and `104 ms` at `72 °C`.
- `57` builds lost too much time to the disk.
- `42` of these builds used a hot disk.
- `diskshare.py` reads the heat of the disk.
- It calls the disk hot at `70 °C`.
- It calls the disk cool below `69 °C`.
- A hot disk gives a card with no build `100 MB` each second.
- `company.py` runs one build at a time on a hot disk with much work.
- The queue can always run one build.
- The board puts no limit on writes, since a limit can stop all programs.

## `sdk.sh` sends an SDK's own `flutter` to the queue

- The board puts `shims` first on the `PATH` of each card.
- A script can put a Flutter SDK in front of `shims`.
- Its `flutter` then took no slot and used no folder in RAM.
- `4` such tests at once wrote `25 GB` in ten minutes.
- Now `sdk.sh` gives that script its own `flutter` and `dart`.
- They call the `flutter` in `shims`, and it keeps the version.
- `search.sh` loads `sdk.sh` in the shell of each card.
- Each `bash` script of the card loads it by `BASH_ENV`.
- Only a script that names an SDK folder gets the two.
- In any other script, `command -v flutter` still gives a path.
- `sdk.sh` does not catch a call by the full path.
