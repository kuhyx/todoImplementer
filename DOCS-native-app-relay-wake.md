# The phone shows notes with the help of `app-store`

`DOCS-native-app-relay.md` tells how the app and the PC talk.

## The PC writes the counts and the phone shows them

1. The PC keeps the last board that it sent to the phone.
   `pinger.py` checks what changed in each new board.
   A card that moves to `needs_you` makes news.
   It makes no news if its `needs.category` is `auto`.
   A card with a new `run_failed` or `checks_failed` makes news too.
2. The PC waits `20 s` (`SETTLE_S`).
   Then `relay/wake.py` writes the news once.
   It needs one phone with `notify` in `presence/clients`.
   It writes the node `wake/v1/com-kuhy-todo_implementer`.
   The node holds the counts of `relay-nodes.schema.json#/$defs/wake`.
   It holds no names, for the PC does not seal it.
3. The phone shows one note on `attention_v1`.
   The note shows the app's sign and the counts.
   A tap on the note brings up the one card that waits.
   If more cards wait, the tap brings up `Needs you`.
4. If the write fails, the board shows `Phone notifications are off: <cause>`.
   `relay/status.py` keeps the cause as `NOTIFY`.
   The next good write clears it, and a new start clears it too.
5. The phone must show the note in `30 s` (`p90`, `D4`).
   The hold on the PC takes `20 s` of that time.
6. `notify_test` writes the node at once.
   It gives back `not_found` when the phone has its notes off.
   It gives back `upstream_unavailable` when the write fails.
   All his phones read the same node, so each one shows the test.

## `app-store` wakes the app

kuhy chose this on 2026-12-28.
It frees his apps from the code of `Firebase`.

- `app-store` keeps one stream of `wake/v1` for all his apps.
- Each app has one node there.
- The node takes its name from the package, with `-` for each `.`.
- A node holds `id`, `at` and `data`.
- `app-store` sends each new node to its app as `com.kuhy.action.WAKE`.
- `WakeReceiver` gets the `id` and the `data`, and `Push.kt` holds its code.
- The app does not have to run for that.
- `com.kuhy.permission.WAKE` guards both ends.
- Android gives it to apps with the same key.
- So a build with a wrong key gets no notes.

## The app gives `app-store` its sign-in

- `app-store` needs a sign-in to read the node.
- The app sends its own each time he brings it up.
- `Push.login` starts `com.kuhy.app_store/.WakeService` with `com.kuhy.action.LOGIN`.
- It sends `api_key`, `database_url` and `refresh_token`.
- So he must bring up the app once.
- If the phone lacks `app-store`, the app still works but shows no notes.

## A phone that missed news still gets it

- The PC keeps just the last node.
- A phone gets that one when it comes back.
- A fix may have the place of news that he did not see.
- So each node also tells the time of the last news as `news`.
- The phone keeps the last `at` and the last `news`.
- It drops a node with an old `at`.
- It makes a sound when it does not know the `news`.

## The phone and the PC tell kuhy when a task needs him

He made this wish on 2026-12-25, and `c7a42fa0-0` holds it.
`pinger.marks` reads the `tasks` and the `sessions` of the board.

- `needs_you` counts the cards that wait for him.
- `finished` counts the cards that say they did their work.
- `failed` counts the runs and the checks that broke.

The phone shows the counts like this: `❓ 2   ✅ 1   ❌ 1`.

## The phone draws its own note

- `lib/notify/phone_push.dart` asks him once if it may show notes.
- The app writes the node `presence/clients/{dev}` each time he brings it up.
- `Push.kt` draws the note, and it needs no live app for that.
- `Push.kt` draws no note while he looks at the app.
- The app writes `notify` there, so the PC knows if the phone shows notes.
- An old app does not send `notify`, so it gets no notes.

## The phone takes back a note that is not true

He told us on 2026-12-25 that the note was at times not true.
Part `5810f172-0` holds his words.

- A session rests when its turn ends, but a job can wake it.
- We read the logs of `190` such wakes, each past `10 s`.
- The first `20 s` held `31` of them.
- So the PC holds the news of a card for `20 s`.
- The PC sends the counts once more when a card stops its wait.
- The PC marks a fix with `quiet` as `1` and news with `0`.
- A fix makes no sound, but for news he did not get yet.
- A fix can change a note, but it draws no new one.
- If no card waits, `Push.kt` clears the note.
- Some jobs wake a session past the `20 s`.
- Then the phone shows a note, and the fix clears it.

## A tap brings up the card that waits

He wants a tap to take him to the one card that waits.

- The app first shows the board it kept, and that board is old.
- So a tap makes the app read the board on the PC (`BoardRelay.fresh`).
- The app shows `LoadProgress` while it reads.
- The app gives the PC `10 s` (`kFreshPatience`).
- Then the app shows the board it kept.
- If just one card or session waits, the app shows it.
- If more wait, the app shows `Needs you`.
- The note holds no names, so `deskCards` finds the card.
- The page on the PC has the same rules.
- A tap can also start the app.
- Then `phone_push.dart` asks `MainActivity.kt` for the tap.

## The page on the PC draws notes too

- `desk_notes.dart` asks the browser to show each note.
- The server shows no notes on the PC.
- The page keeps the same rules as the phone.
- The page takes the first board as old news.
- Each card gets one note, and the note shows its name.
- If more than three cards change at once, they share one note.
- A click on the note brings up the card.
- The page draws no note while he looks at it.
- He must tap the bar on top of the board once.
- Then the page also reads the board while he looks at some other tab.
- The tap also shows one note, so he sees that it works.
- This PC has no tool that draws notes for the browser.
- So the browser must draw the notes.
- It does that when he sets `alerts.useSystemBackend` to `false`.
- The file `user.js` of his browser sets it.
- The bar tells him when the browser fails to draw a note.
- He must keep the page in a tab, or he gets no notes.
- The tab shows a count of the cards that wait for him, like `(2) todoImplementer`.
- The name of the page needs no tap.
