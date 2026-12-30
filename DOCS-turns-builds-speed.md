# This page shows how the board makes one build fast

`DOCS-turns-builds.md` shows how three builds share the PC.

## This mode tests all the files in one run

- `flutter test` builds each test file on its own.
- So 67 files kept a build slot for `127 s`.
- A line in `dart_test.yaml` turns this mode on.
- That line reads `# buildlock: one-compile`.
- Then the lock adds `--experimental-faster-testing`.
- This mode takes `38 s` for the same 349 tests.
- One file on its own does not use this mode.
- These flags turn the mode off: `--coverage`, `--platform`, `-d`.
- `integration_test` does not use this mode.
- `--platform chrome` gets `/usr/bin/chromium` as its browser.
  This PC has no Google Chrome, and `flutter` then hung for `204 s`.
  You set `CHROME_EXECUTABLE` to use your own browser.
- All the files share one process in this mode.
- So a test must poll its own work.
- A fixed wait breaks a test here.
- You add the line once the tests pass three times with the flag.
- In this mode `flutter` runs the tests of code with a type error too.
- It prints the error and still says `All tests passed!`.
- So `flutter_checked.py` and `flutter_parts.py` look for that error and fail the run.
- The flag typed by hand has no such check.
- `app/test/support/scratch.dart` gives each test a folder in RAM.
- So a slow disk does not stop a test.

## `flutter_parts.py` cuts a big set in parts

- One run gives all the tests one thread.
- The 516 files of `kartka` took `80 s` that way.
- So `flutter_parts.py` cuts a set of 80 or more files.
- Each part takes 40 files or more.
- One slot holds four parts at most.
- A line in `dart_test.yaml` sets the file count of a part.
- That line reads `# buildlock: files-per-part=20`.
- `design-gallery` has that line.
- Each part gets a fair share of the code.
- A `runAsync` call adds weight to its file.
- Each `flutter` has its own folder, `build/partN`.
- The last line shows the sum of all the parts.
- In the first mode one `flutter` builds the tests of all the parts.
- Then `flutter_testers.py` runs the parts side by side.
- Each part had its own `flutter` before, and each one built the shared code.
- The 521 files of `kartka` took `46 s` to `77 s` that way.
- They now take `29 s` to `35 s`.
- Some PCs do not let it do that.
- There each part still starts its own `flutter`.
- A small set takes a free folder too.
- Two runs in one folder broke each other.
- These flags keep a run whole: `--file-reporter`, `--machine`, `--update-goldens`.

## `--coverage` needs one big test file

- `--coverage` turns the first mode off.
- A line in `dart_test.yaml` turns this mode on.
- That line reads `# buildlock: one-bundle-coverage`.
- Then `flutter_bundle.py` writes `build/bundle/<hash>/all_test.dart`.
- That file calls the `main()` of each test file.
- The 26 files of `personal-finance` took `111 s` at worst.
- They now take `24 s`.
- The tests share all their state here.
- A test with `testWidgets` turns the network off for all files.
- So `ownNetwork` turns it on again for the others.
- All tests can share one `flutter_test_config.dart`.
- Two of these files turn this mode off.
- It cuts a set of 80 or more files here too.
- One run of `flutter` does all the parts.
- So the PC builds the shared code once.
- Each part had its own `flutter` run before.
- A full PC had room for two of them.
- The 262 files of `tutor` took `71 s` that way. They now take `50 s`.
- A big set does not need the flag for this mode.
- `--name` and `--plain-name` turn that off.
- `--branch-coverage` and `--merge-coverage` keep a run whole.
- Shared state breaks some tests.
- For them the line reads `# buildlock: coverage-parts`.
- Then each test file has its own program.
- `flutter_parts.py` still cuts the set into parts.
- Each part writes its own coverage file, and it adds them up.

## `flutter_warm.py` keeps the built packages

- Each part builds `flutter` and all its packages first.
- That took `20 s` in `kartka`.
- So `flutter_warm.py` keeps the program of a green run.
- The next run starts from it and needs `6 s`.
- A new worktree gets it too.
- Each run builds the files of the repo again.
- With coverage, a new version of a package needs a full build.
- Other runs build only that package again.
- `flutter_view.py` shows them the repo at one fixed path.
- Only that run sees the path.
- It prints the real paths.
- Such a run saves a new file after a day.
- It also does that when a package has changed.
- `~/.cache/todoImplementer/flutter-seeds` holds the files.
- It keeps the last 24. A repo has one per mode and version.
- With eight, `10` repos pushed each other's out.
- A failed build drops its file.
- You can clear that folder at any time.

## `flutter_worker.gradle` speeds up a phone build

- `gradle` runs one task of an app at a time.
- So one task of `25 s` held up all the next tasks.
- `app/android/flutter_worker.gradle` runs that task next to the rest.
- The build took `69 s` and now takes `44 s`.
- The new build makes the same app.
- The other phone apps use the same file.
- More RAM did not speed it up.

## `buildlock.TUNING` sets the limits for each build

- `GRADLE_OPTS` gives `gradle` four threads and `3 GB` of RAM.
- `GRADLE_OPTS` beats `~/.gradle/gradle.properties`.
- It cuts the `kartka` build from `50 s` to `42 s`.
- `buildlock_gradle.sh` sets them when a build has none.
- It adds them to a `gradlew` call too.
- A build of `app-store` has none.
- That build now takes `34 s` and not `38 s`.
- It also needs less than half the work.
- `CARGO_BUILD_JOBS=4` gives `cargo` four jobs.
- `MAGICK_MEMORY_LIMIT` gives `magick` `1 GB` of RAM.
- With no limit, one run took `12 GB`.
- `MAGICK_MAP_LIMIT` lets it use `4 GB` of disk next.
- The board sets no `MAKEFLAGS`, since `make` runs one job.

## `halves.py` gives each build its own half of the PC

- The PC has `24` threads in two halves.
- Each half has its own `L3` cache.
- Linux put two builds on both halves.
- Then each build took `50 s` to `54 s`.
- With one half each, both take `45.6 s`.
- One build with no other build takes `43.5 s`.
- We timed this on 2026-12-27.
- So the board gives each live build one half.
- The board treats its own `qemu` as a build.
- Two builds share a half when `qemu` needs a full one.
- That gave a small gain in 3 of 5 runs.
- We timed three builds in 5 runs.
- The last build took `56 s` with halves.
- It took `61 s` with no halves.
- One build with no other build gets the full PC.
- The board checks this each `2 s`.
- A program that picks its own threads keeps them.
- `pacman-yay-gui` builds a big package for hours.
- It runs that build in the group `pygbuild.slice`.
- That group gets only the time that no one else needs.
- But two threads share each core.
- So that group still slowed an app build down.
- Now a live build gets one half.
- That group gets the other half.
- With no live build, the group gets the full PC.
- The board does this for each group with `cpu.idle` on.

## `behind.py` lets a build go before the other work of the sessions

- You start some `claude` sessions by hand.
- The PC puts these sessions in the group `app.slice`.
- That group got `100` times the time of a build.
- The board has no limit for `app.slice`.
- One session ran `gitleaks` on 2026-12-28.
- That took `17.7` of the `24` threads.
- A build of `11 s` then took `60 s`.
- The board now checks these sessions next to each build.
- A command may take two threads for `3 s`.
- Then the board puts it in the group `todoimplbehind.slice`.
- That group gets only the time that no one else needs.
- `halves.py` keeps it off the half of the build.
- The command runs on, and no one stops it.
- We timed a build of `17 s` next to `20` full threads.
- It took `50 s` to `55 s` before.
- It takes `21 s` to `24 s` now.
- The board never moves `claude` or your own apps.
- A moved command can start a build.
- The board puts that build back in its old group.
- The board does the same for the commands of a card.
- One card left `36` loops with no end on 2026-12-29.
- They took `18` of the `24` threads for `11` minutes.
- All cards share `22` threads, and the loops used them up.
- So a build of `9 s` took `73 s`.
- The board now moves such a command to `todoimpl-behind`.
- `todoimpl.slice` holds that group and limits its RAM.
- The board gives that group `8` threads at most.
- The board also moves a loop that has lost its shell.
- Each of the `36` loops used only half a thread.
- So the board adds up all the loops of one card.
- It moves each loop that takes time.
- It does not move a server that does no work.
- The board never moves a `qemu` of a card.
- `chromium` asks `systemd` for its own group in `app.slice`.
- So it left the group of its command.
- One card ran `8` of them on 2026-12-30.
- They took `5` threads, and they went before each build.
- After that, `3` builds took more than `62 s`.
- With no other work, they take `49 s` to `58 s`.
- The board now moves `chromium` to the group of its command.
- The board does this only for one with no window.
- You may use one with a window.

## `contention.py` tells a slow build from a full PC

- A build can hold up its own threads.
- The board blamed other work for that time.
- So it took a slow build for a full PC.
- Now `crowd.py` counts the threads that other work used.
- The board blames other work for that share only.
- It never blames other work for more time than that work used.
- If the PC is free, the repo of the slow build gets the fix.

## The board runs `ninja` with no other build

- `cmake` and `ninja` start `26` jobs at once.
- That fills all `24` threads.
- With no other build, one took `41 s`.
- Next to an app build, it took `42 s` to `66 s`.
- The app build then took `73 s`.
- With no `ninja`, it took `50 s`.
- We tried halves, weights and limits.
- None of them kept both builds fast.
- We timed this on 2026-12-27.
- The other builds end first.
- Then the board gives `ninja` a slot.
- The next builds wait for `ninja`.
- It then gets both halves of the PC.
- `capped.sh` gives a build `2.4` threads.
- So the board lets that `ninja` run next to a build.
- `buildlock_room.sh` has this rule in `whole`.
- `flutter attach` is no build and needs no slot.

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
- Now a card with no build keeps `1 GB` of files.
- A program can keep a file in RAM with `mmap`.
- The board does not count that file.
- The board once dropped a mapped model of `3.3 GB`.
- Its server then read it again and again.
- The board drops the rest each `2 s`.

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
- `capped.sh` keeps them on the disk too.
- The mode with one build for all files does not need this.
- The lock drops the folder when the run ends.
- `disktmp.py` drops the folder of a killed run.

## The board blames the PC only for the work of other jobs

- `capped.sh` gives a job `2.4` threads.
- That limit makes the build wait.
- The board blamed the PC for that wait.
- Now `contention.py` takes that wait off.
- The repo of the build then gets the error.
