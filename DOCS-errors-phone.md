# App errors: waiting for the phone, and the emulator when there is no Pixel

Split out of `DOCS-errors.md` (contract, sources, the loop, start gate, ship policy, settle, the page).

## Waiting for the phone (`appfix.py`, `phone_sched.py`)

A deploy that fails because the phone is away is not a failure that needs kuhy. After the failed deploy of a Ship,
`appfix.phone_wait` records `extra.phone_update` when the deploy exited 30 (`phone_deploy.sh`: phone unreachable),
or when the run is an error run and the Pixel (`23181JEGR08034`) is not in `adb devices`. The run rests `failed`
with its error text ("pushed, not deployed ..."), the push stays recorded (`pushed.json`), and
`board.status.compute` says `waiting_phone_update` (column Running, not Needs you). The card line reads "wait for
phone to connect, then update the app"; actions are Retry (deploys now) and Cancel.

`PhoneWatcher` (every 5 s, adb only while something waits) now also lists these cards (`phone_updates`). When the
Pixel attaches it restarts each one (`Scheduler.phone_update_start`): `ship()` sees its own push and only deploys
again (T1968), then closes the note and marks the ledger. Five phone waits per cycle; the sixth failure is an
ordinary one (Needs you). A new cycle forgets `app_error` and `phone_tries`.

The repo card is `failed` meanwhile, so the loop starts no other card of that repo until the update is done.

### No Pixel: the emulator (`emudeploy.py`, `phoneowed.py`, T2635)

Before that wait, a deploy that exited 30 runs once more on an emulator. So does a red deploy whose tail says the
phone is away ("not connected", "unreachable", `emudeploy.PHONE_AWAY`) while the Pixel is not in adb: kartka,
dufs-cloud and todo-app exit 1 for it (T2687). This happens only when
`~/.claude/scripts/emulator_run.sh` exists (`$TODOIMPL_EMULATOR` overrides the path). `runner/emudeploy.sh`
boots an emulator for the deploy unit, waiting in the emulator queue for up to 600 s. It runs the same command
with `ADB_SERIAL` and `ANDROID_SERIAL` set to `emulator-<port>`, `TODOIMPL_DEPLOY_TARGET=emulator` and both APK ABIs, then stops the
emulator. If no emulator comes up, the script exits 31.

- Green: the run counts as deployed and closes. This includes an umbrella child, which no longer fails because
  the phone is away. The evidence names the emulator and says that the Pixel was unreachable. The repo goes on
  the phone-owed list, `<root>/phone_owed.json`.
- Red, or no emulator: the deploy keeps exit 30, so the phone wait above applies as before. The tail adds what
  the emulator did.
- A deploy record is reused only for the same command, so an emulator green never stands in for the Pixel. A
  resumed Ship tries the Pixel first.

`PhoneWatcher` also polls adb while the list is not empty. When the Pixel attaches, `phoneowed.pay` deploys each
owed repo as its own deploy unit. The unit runs in `<root>/phoneowed-<owner>_<name>/wt`, a detached worktree at
origin's newest commit, using the deploy line from that commit. A green deploy drops the entry. A push that came
while the deploy ran is deployed again after it. A red deploy waits 60 s × tries before the next attempt. After
three reds with the Pixel attached, the entry moves to `given_up` with its tail, and the server log names it. A
repo whose deploy needs the real device (a device owner, for example) can read `TODOIMPL_DEPLOY_TARGET` and skip
its device-only health check on an emulator.
