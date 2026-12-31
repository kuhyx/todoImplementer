# What the phone keeps, and how it saves its charge

`DOCS-native-app-relay.md` lists the nodes and tells who writes them.

## The app keeps its data for when it has no net

`app/lib/sync/offline_relay.dart` does this part.
It keeps the last value of each node on the phone.
It keeps the `task_detail` of each card too, up to `kDetailBudget`.
When that is full, the app drops the ones it got first.
The app shows this copy first, then the live one.
It reads a card's `task_detail` once more when the `updated` of that card moves.
It does the same for a card whose `task_detail` it dropped.
The app once read `200` of those each minute.
If the board stream breaks, the app waits 2 seconds and tries once more.
It then makes each wait twice as long, up to 60 seconds.
So a break in the net does not wipe the board.

`app/lib/sync/outbox.dart` keeps each `new_task`, `task_send` or `note_set` that the app could not send.
It keeps those that end in `offline`, but none that end in `timeout`.
The app shows such a card at once, with a mark.
The next board read sends them all, the first one first.
Each one needs a `ULID`, since the server takes no other kind.
So the app gives a new `ULID` to each one that lacks it.
One with no `ULID` once held up all the rest (`c519e970-2`).

## The app saves the phone's charge

On 2026-12-24 the app read `2.7 GB` in one day.
That took `57 mAh` of the phone's charge.
The app read whole nodes once more each second while you used it.
So the app now does these things:

- `sync/pace.dart` leaves at least 3 seconds from one read of a node to the next.
- If a node moves in that time, the app still reads it just once.
- When you send a change, the app reads the board at once.
- Once a minute the app reads the `task_detail` of each card that moved.
- The app sends four such asks at a time.
- The app reads just what changed in a node: see `DOCS-native-app-relay-publish.md`.
- The app writes its copies to the disk once in 5 minutes at most.
- It writes the rest when you leave the app.
- The app reads the `sessions` node just while the `Sessions` tab shows.
- The app draws just the tab you see.
