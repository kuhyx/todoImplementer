# Relay contract: FCM notifications

Split out of `DOCS-native-app-relay.md` (running it, layout, sealing, kinds, images, results, guards).

## Notifications (FCM)

1. The worker keeps the last board snapshot it published. After each publish it compares cards: a card that newly
   has column `needs_you` with `needs.category` other than `auto`, and a card whose `needs.kind` newly is `run_failed` or `checks_failed`.
2. Any such change sends one data-only FCM message (HTTP v1 API) to every `presence/clients/*` entry with a non-null
   `fcm` token, coalesced over 2 s. Payload: `relay-nodes.schema.json#/$defs/ping`, counts only, no titles, no ids.
3. The app shows one notification on channel `attention_v1` (ids are versioned; a change means a new id): the app
   glyph and the counts as badges, no text. Tapping opens the board on the Needs you column.
4. Credential: the Firebase service-account key at `~/.config/todoImplementer/fcm-service-account.json` (0600),
   never in the repo. A missing or failing key shows as the board `alert`, never as silence: kind `relay`, text
   `Phone notifications are off: <cause>` (`relay/status.py` NOTIFY, after the relay's own cause). Put the key
   in place with `scripts/fcm_key.sh` (opens the console page, waits for the download, moves it, checks it);
   `scripts/fcm_key.sh --verify-only` or `python -m todoimpl.relay.fcm_check` only checks that Google issues a
   token for it. The key is read again on each token fetch, so a new key needs no restart.
5. Budget: change on the PC to notification on the phone, 10 s at p90 (D4).
6. Code: `relay/pinger.py` (which changes ping, coalescing, `notify_test`), `relay/fcm.py` (RS256 assertion with
   `cryptography`, cached access token, data-only HTTP v1 send). `notify_test` answers `not_found` when the
   asking device has no token or FCM no longer knows it, `disabled` without a usable key, and
   `upstream_unavailable` (retry) when FCM refuses. A token FCM reports as gone is skipped, not an alert.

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
- The build reads `~/.config/todoImplementer/fcm-app.json` for each package.
- `python -m todoimpl.relay.fcm_app` writes that file.
- You must run it once more when you add a package.
- If a build lacks the file, the phone shows no notes.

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
