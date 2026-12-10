# The board turns the free credits off and back on

`credits/revive.py` holds the code; `credits/errors.py` and `credits/setting.py` help it.

## The board turns the credits off

- A credit turn or a batch call can hit an empty balance.
- The API then sends `Credit balance is too low` or a `billing_error`.
- The board then turns the credits off on its own (kuhy, 2026-11-28).
- It writes `credits_fallback: false` and `credits_off: {reason, at}` to `settings.json`.
- The strip shows a chip: `credits off: balance too low, <time>`.
- The card keeps its state: the plan takes its turn at once.
- When the plan has hit its limit, the turn waits out the window.

## The board turns them back on (kuhy, 2026-12-10)

- No API reads the balance with this key.
- `count_tokens` sends 200 at $0, so it tells the board nothing.
- So the board sends one paid call: a Haiku message with `max_tokens` 1.
- That call costs the credits about $0.00001.
- The board sends it at server start, then each half hour.
- It sends it only while the `balance too low` mark holds.
- A 200 shows the balance pays, so the board turns the credits on.
- It drops `credits_off` and sets `credits_fallback: true`.
- Each run in `paused_limit` takes the credits at its next tick.
- The 95 % week hold stops runs, and those runs take the credits too.
- A balance error keeps the credits off.
- A `5xx` or a key error proves nothing; it keeps them off.
- A network error proves nothing too; it keeps them off.
- The board never flips kuhy's own switch-off.
- It skips a switch-off for some other cause.
- It skips the probe when `credits_purchased_usd` holds more than $0.
- In that case a 200 could prove bought cash, not the free grant.
- kuhy's play button in the strip still turns the credits on at once.
- That button calls `POST /api/settings/credits-fallback` and drops `credits_off`.

## The board meets other key errors

- A bad key or a spend cap stops the credits too.
- The board does not try those calls again.
- It writes `credits-exhausted` and keeps it to the end of the limit.
- The run rests in `paused_limit` and shows `free API credits exhausted`.
- When the plan's limit ends, new turns use the plan.
