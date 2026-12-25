# How the PC writes a node and the app reads it

The file `DOCS-native-app-relay.md` lists the nodes.

## The app reads what the PC writes

The PC writes a node when its `JSON` is new.
It waits at least `250 ms` from one write to the next.
One `PATCH` holds the new `delta` and the new `rev`.
At times it holds a new `pack` too.
So a phone sees all of a change or none of it.

The app streams `rev` and `presence/workers`.
In a browser it stops the `rev` stream while an ask runs.
The phone does not stop it.
So the phone's list shows each change at once.
`app/lib/sync/snap_reader.dart` reads the rest:

- One `rev` back, the app reads that one `delta`, near `1 KB`.
- More than one back, it reads each `delta` from there on.
- With no copy, or an old one, it reads the `pack` first, `700 KB`.
- `rev/from` tells the app which copy is too old.
- The whole sessions list has `2.7 MB`, and the app once read it each `9 s`.

Each `delta` names the value it starts from.
If the app holds some other value, it reads the `pack`.

The code in `relay/packs.py` keeps the tree small.

- It first tests that the old value plus the `delta` gives the new one.
- It adds up the size of each `delta` since the last `pack`.
- At half the size of that `pack`, it writes a new one.
- It drops the old ones when all of them weigh more than the `pack`.

Both sides run the tests in `contracts/treediff-cases.json`.

The app has no live feed since 2026-12: we cut `watch/{dev}` and `live/{card}`.
The card sheet shows the card's session transcript in its place.

A `snapshot_refresh` makes the PC write each new node at once.
The app sends it on its first start.
It sends one too when you pull the list down.
