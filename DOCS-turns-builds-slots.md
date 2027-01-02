# This page shows how builds share the slots and the RAM

`DOCS-turns-builds.md` shows how a build takes a slot.

## Why the lock has three slots

We timed 108 builds on 2026-12-24.
The PC held one, two or three builds at a time.
Each build kept 81 to 84 % of its full speed.
The count of builds did not change that.
So three slots do the most work.
Two slots would do a third less.

## Each build needs free RAM too

The cards filled the RAM of the PC on 2026-12-24.
One `flutter test` split into four runs and took `10 GB`.
Three slots held three of those builds.
The board may use `18 GB`.
So a build now needs a free slot and free RAM.

- A build starts at once when no other build runs.
  This way each card gets its turn.
- A build next to a live build checks the free RAM first.
  It needs `3 GB`. A `flutter test` needs `5 GB`.
  A `flutter test` that names its test files needs `3 GB`.
- A live build can still take more RAM.
  The next build leaves that RAM free for it.
  It does this until the live build ends.
- The line knows the top RAM of each kind of build.
  A build may take `3 GB`. A `flutter test` may take `8 GB`.
  The line then takes off the RAM that the build holds now.
- The line counts the runs of a test after `25 s`.
  Each run may take `2.5 GB`.
- The old rule left this RAM free for `25 s` only.
  A test takes its top RAM after a minute or more.
  Four tests filled the RAM on 2026-12-24.
  The cards took `17 GB` and Linux killed a program.
- The next build also leaves RAM free for each build in front of it.
- A check of the board leaves its RAM free for `120 s`.
  A check on 2026-12-24 saw 23 test runs.
  19 of 20 runs use less than `6.6 GB`.
  The top run takes `8.6 GB`.
- The PC tells the board its free RAM.
  The board's own cap can leave less. Then the build counts that.
- A card checks the RAM once more each `2 s`.
  Its message shows the free RAM and the RAM it needs.
- `flutter_parts.py` starts one run for each `2.5 GB` of free RAM.
  It starts two to four runs for a big set of tests.
  The mode `one-bundle-coverage` needs only one run of `4.6 GB`.
  Next to a live build it counts only the RAM that build leaves.
- Cards read the rule in `buildlock_room.sh` (`held_grows`).
  The board reads the same rule in `buildroom.py` (`grows`).

## The board gives a slow build more room

We timed three builds at once on 2026-12-27.
Each build took 29 % more time than a build with no other build.
With two builds, each build took 5 % more time.
A build of `55 s` then broke the limit of `60 s`.

- The board keeps the time of each build in `build-times.json`.
  It counts the time the build needs with no other build.
- The board takes the top time of the last five runs.
- The board lets three builds run at once if each needs less than `45 s`.
- The board lets two builds run at once if each needs less than `53 s`.
- A build of `53 s` or more gets the full PC.
- The board counts the time of a live build too.
  A live build of `53 s` or more gets no new build next to it.
  A long build that only waits still shares the PC.
- A new build can share the PC with one build.
- A game takes half of the cores.
  The board then pairs two builds if each needs less than `45 s`.
- Other work can fill the PC too.
  The board counts the cores that this work leaves free.
- Each build needs three of the 12 cores.
  So the board starts one build for each three free cores.
- A hot disk slows each build down.
  The board then starts one build at a time.
- `company.py` checks this each `2 s`.
  It writes the counts to `build.most`.
- The line reads that file in `read_most`.
  The line skips a file of more than `60 s`.
- The board never stops a live build for this.
- A build starts at once when no other build runs.

## One session shares its RAM

`capped.sh` gives `4 GB` to each session.
Three builds filled it on 2027-01-01.
The PC then read the same files again and again.
It stopped 196 programs in five hours.
This made each build on the PC slow.

- `flutter` needs `2500 MB` (`POOL_FLUTTER`).
- All other builds need `1600 MB` (`POOL_MB`).
- The queue starts a build when its session has room.
- The queue also counts the builds that wait before it.
- A build without room waits, and other sessions pass it.
- The queue always starts the first build of a session.
- `buildlock_pool.sh` has the code for this.

## A place in line keeps a free slot for a short time

A build waits `40 s` in one call. The card must then make the same call again.
The line keeps the place of that card for `120 s`.
The old rule kept a free slot for that card all this time.
We watched the line on 2026-12-24.
The old rule left the slots empty 44 % of the time.
Most cards made the next call in `15 s`. Some cards took `60 s`.

- A place keeps a free slot for `20 s` (`HOLD`).
  A quick card finds its slot free.
- The next build in line can then take the slot.
- A late card still has its place for the rest of the `120 s`.
  The line then ranks this place as `high`.
  So its card gets the next free slot.
- The PC never runs a fourth build for a late card.
- Each card in the line reads each place.
  This short read does not turn an old place into a build.

## A phone app keeps its place in line

The store makes a phone app in two or three builds.
Each build took a new place at the back of the line.
One app had to wait for the full line three times.
We saw this on 2026-12-30.

- The store gives its builds one file (`TODOIMPL_BUILD_PLACE`).
- Each build writes its place in that file at its end.
- The next build of the app takes this place back.
  It has `120 s` for this.
- The app keeps the place from its first build.
  It does not pass a card that came first.
- The PC still runs `3` builds at one time.

## Small jobs take no build slot

An install or a code check needs less RAM.
Long test runs made these jobs wait on 2026-12-24.
So these jobs now have their own line and four slots.

- The line takes `pnpm`, `npm` and `yarn` jobs.
- The jobs run `install`, `i`, `ci`, `lint` or `lint:*`.
- It takes web jobs too: `exec astro`, `exec vitest` and `exec tsc`.
- It takes a script of `package.json` if each command in it is light.
  The file `buildlock_web.sh` lists them all.
  A script that runs `cargo`, `playwright` or `node` takes a build slot.
  A script that the line can't read takes a slot.
- It takes short Dart jobs too.
  The file `buildlock_dart.sh` has their rules.
- A web job gets `VITEST_MAX_WORKERS=4` if you set none.
- A repo can name its own small `uv run` jobs.
  Its `pyproject.toml` has one line for each: `# buildlock: small coach.ideas`.
  The line then takes `uv run python -m coach.ideas`.
- For the name `pytest`, the line takes a run on named test files.
  A run of all tests takes a build slot.
- The line takes `flutter gen-l10n` too.
- It takes `dart run coverage:format_coverage`.
- It takes a Dart script that only reads and writes files.
  A script that starts a process takes a build slot.
  A script with a `package:` line takes a build slot.
- It takes `smoke.py` of `site_app`.
- It takes `uv run --with playwright python shot.py`.
  The script must start one browser, one time.
  One page took `752 MB` and `37 s` on 2026-12-24.
  A script that starts a process takes a build slot.
  A script with a second file takes a build slot.
- It takes `flutter test` on one named test file, also with `fvm`.
  One file took `0.8` to `1.3 GB` on 2026-12-24.
  Three files took more than `2 GB`, so they take a build slot.
  A folder, all tests or a new flag takes a slot too.
- It takes `dart test` and `dart run x.dart` on 1 to 4 named test files.
  The package must not use the Flutter SDK.
  One file took `0.3 GB`, with coverage `0.7 GB`, on 2026-12-25.
  Four files with coverage took `1.1 GB`.
  Live tests and browser tests take a build slot.
- It takes `dart compile kernel mcp/todo_mcp.dart -o` and one file.
- It takes `dart compile exe x.dart -o y` in a package without Flutter.
  It also takes `kernel` and `aot-snapshot`.
  The gate of `utils` took `0.2 GB` and `2.4 s` on 2027-01-01.
  A page for the web, `js` or `wasm`, takes a build slot.
- It takes `pnpm exec wrangler d1 migrations apply` with `--local`.
  It never takes a `--remote` run.
- Next to a live build, a small job needs `2 GB`.
- A build leaves `1.5 GB` free for a young small job.
  The queue takes off the RAM the job holds.
  The free RAM counts that RAM already.
- `buildlock.sh --queue` marks these jobs with `small`.
