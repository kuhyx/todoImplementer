# What the phone keeps, and how it saves its charge

`DOCS-native-app-relay.md` lists the nodes and tells who writes them.

## The app keeps its data for when it has no net

`app/lib/sync/offline_relay.dart` does this part.
It keeps the last `snap/board`, `snap/sessions` and `snap/usage` on the phone.
It keeps the `task_detail` of each card too, up to `kDetailBudget`.
When that is full, the app drops the ones it got first.
The app shows this copy first, then the live one.
It reads a card's `task_detail` once more when the `updated` of that card moves.
If the board stream breaks, the app waits 2 seconds and tries once more.
It then makes each wait twice as long, up to 60 seconds.
So a break in the net does not wipe the board.

`app/lib/sync/outbox.dart` keeps each `new_task` or `task_send` that the app could not send.
It keeps those that end in `offline`, but none that end in `timeout`.
The app shows such a card at once, with a mark.
The next board read sends them all, the first one first.
Each one needs a `ULID`, since the server takes no other kind.
So the app gives a new `ULID` to each one that lacks it.
One with no `ULID` once held up all the rest (`c519e970-2`).

## The app reads just what is new

`relay/snaplog.py` keeps a log of each big node.
Each `rev` of a node has one entry in the log.
The entry tells what is new in that `rev`.
The app reads each entry that came since its own `rev`.
It then puts them in its copy.
`app/lib/sync/snap_log.dart` does this part.
One entry of the board takes `184 bytes`, and the whole board takes `225 KB`.
One entry of the sessions takes `1.6 KB`, and the whole node takes `2.65 MB`.

The log holds the whole node too, at `full`.
The app reads `full` when the log has no entry for its own `rev`.
A new `n` in that entry means a new log.
The app reads `full` in that case too.
The server adds up the size of the new entries.
At half the size of `full`, it writes `full` once more.
It then drops the entries that came first.

`relay/difflog.py` lists what an entry can say.
The tests hold the server and the app to `contracts/relay-diffs.json`.
The web page and old apps still read `snap/`.
The app reads `snap/` too when the server keeps no log.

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
- The app writes a big node to the disk once in 30 seconds at most.
- It writes the rest when you leave the app.
- The app reads `snap/sessions` just while the `Sessions` tab shows.
