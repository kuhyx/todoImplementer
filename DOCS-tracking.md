# Tracking an umbrella run and the free-token strip

kuhy asked (2026-11-10) for a view of an umbrella run that shows progress, the state of each task and its
problems, and how many free tokens are left. Both are text-free (icons and numbers; words only in `title` and
`aria-label`, textgate). Resilience of the run itself: `DOCS-resilience.md`.

## The tracking view

Route: `#umbrella=<card id>` on the board page (`web/src/track/`), opened by the icon link on an umbrella card
and in its drawer; the back icon returns to the board. Works at 390x844 (one column) and 3840x2160 (a grid).
Data: `GET /api/umbrella/<card id>` (`contracts/track.schema.json`, `umbrella/track.py`, `service/tracking.py`),
refetched on every event of the existing SSE `GET /api/live?id=<card id>` and on a 5 s poll as fallback; a
failed fetch keeps the last data marked stale. 404 until the umbrella has a run.

| Part | Content |
|---|---|
| Progress | Segments per child coloured done / ready / running / queued / failed, the same buckets as the card, and `needs` (children that need kuhy). |
| Resting | `resting {kind, until}`: why the run waits by itself, with a countdown: `limit` (plan usage), `network`, `gateway`, `killed`, `crash`, `todo`, `turn` (`state.extra.retry_kind`, `DOCS-resilience.md`). |
| Round | The round in progress with its step (`manager`: worktrees, manager and free workers; `checks`; `verdict`) and the history: per round the width, the width that followed (doubled or not), start and end, and each child as `clean` / `coached` / `fixed` / `escalate` plus whether it counted (`ok`). |
| Children | Per child: status icon, repo, stage, elapsed time, issue count, the newest issue (phase, model, symptom) on hover and in an expandable row, resting reason, free-worker attempts and how many were killed, links to the worker log (`GET /api/umbrella/<id>/log/<child id>`, the last 64 KB of the newest `worker-<round>.log`) and to the live feed (the umbrella's drawer: child events arrive there prefixed with the repo). |
| Issues | `free-issues.jsonl` grouped by phase and model: count, fixed, the newest 20 raw lines per group; its log link opens the issues page (below); the raw file stays at `GET /api/task/<id>/issues`. |
| ETA | `ceil(children left / width) x median time a finished child took` (start to gate or done, from the child's `started_at` and last save). `width` is the next round's width or the number of running children, whichever is larger. `null` until one child has finished. A rough bound, not a promise: later rounds double when the free tier is clean, and the tail (live check, checks, gate) is inside the child time. |

Server-computed only: the child status is the one `status.compute` gives; the page sorts and computes nothing.
Elapsed time of a child stops at its last save once it rests (gate, shipped, failed, cancelled). A child
that has no state yet has `elapsed: null`. Round `started` and `ended` are written by the runner from this
change on (older rounds show no duration).

## The issues page

`/issues#task=<id>` (`web/src/pages/issues.astro`, code in `web/src/issues/`) shows one task's
`free-issues.jsonl` as a table, newest first: age (absolute time on hover), repo, phase, model, fixed or open,
symptom and the manager's action in full. Every header sorts; chips filter fixed / open, phase and model, a picker
filters the repo, a box searches every column; task, filters and sort live in the hash. It reads the raw
`GET /api/task/<id>/issues` (no endpoint of its own) every 5 s and parses each line in the page: a line that is
not an issue record shows as a muted raw row, never dropped. The download icon still serves the raw file. The
tracking view's log link and the umbrella block's issue count open this page (T2094).

## Free tokens: what the gateway tells and what it does not

Source: the OmniRoute gateway (`docker` container `omniroute`, `127.0.0.1:20128`, `$TODOIMPL_FREE_GATEWAY`),
read by `gateway/monitor.py` on its own thread every 30 s (each call under a 2 s timeout, one login). `/api/usage`
carries the newest reading as `free` (`contracts/free.schema.json`): no request ever waits on the gateway.
`free.state`: `ok`, `stale` (last good reading older than 90 s), `down` (the newest read got nothing, figures are
the last good ones), `unknown` (not read yet). The strip sits beside the 5 h / 7 d meters. Beside it, the no-limit
runner's row (`nolimit` on `/api/usage`: a wrench, the last repo, a result glyph) is described in `DOCS-nolimit.md`.

Two auth tiers (both read from `~/.config/omniroute/`, never logged or sent to the page):
the API key `api_key` for `/api/v1/models/health` (models that are cooling), and the dashboard session from
`admin_password` via `/api/auth/login` for `/api/providers`, `/api/combos`, `/api/combos/metrics`,
`/api/usage/analytics?period=day`, `/api/usage/call-logs` and `/api/usage/<connection id>`.

What it can show, and from where:

- **Provider state** (`/api/providers`): `ok`, `cooling` (a `rateLimitedUntil` or per-key `cooldownUntil` in the
  future, with the end), `failing` (`testStatus` is not active), `off` (`isActive` false); `backoffLevel` as
  failures. Only whitelisted fields leave the server; the connection record also holds a masked API key and
  account ids and none of it is forwarded.
- **Remaining quota, where a provider reports one** (`/api/usage/<connection id>`): as of 2026-11-10 only OpenRouter
  answers with `quotas` (`free_daily` 50 requests per day, `free_rpm`). Cloudflare answers with an error
  message, AgentRouter wants a console key, and the other 17 connections answer HTTP 400. A quota counts only
  with a `total` above zero and not `unlimited`. The monitor asks every connection once, then only the ones that
  answered, and scans all again every 30 reads. So the strip shows remaining requests for OpenRouter and for any
  provider that starts reporting.
- **Tokens today** (`/api/usage/analytics`, today's UTC `dailyTrend` entry): prompt and completion tokens and
  requests of **every client of the gateway** (all offload tools share one `local-tools` key).
- **Tokens by our runs**: the sum of tokens of the newest 300 gateway calls (`/api/usage/call-logs`) whose time
  falls inside the start/end of one of our free-worker attempts today (`free-workers.jsonl`, a 2 s margin).
  Best effort: a worker running long after the newest 300 calls misses its early calls, and another client
  calling at the same moment is counted. `null` when no worker ran today.
- **Chain health** (`/api/combos` + `/api/combos/metrics`): the `free-best` combo's steps in order, each with its
  provider's state, request count, success rate and last use; the combo's success and fallback rates.
- **Models cooling** (`/api/v1/models/health`): how many of the ~360 models are paused.

What it cannot show, and why: **a remaining token or request budget for providers other than the few that
report a quota.** The gateway itself says so in its telemetry rules: no quota source means `unknown`, never
"exhausted"; for key-based free providers there is no provider API for it. For them the strip shows usage
(tokens, requests), cooldown and test state instead. `quota_known` in `counts` says how many providers have a
real number. The `credits` quota of OpenRouter (total 0) is not a budget and is dropped.

Tooltips (not visible text) carry the provider, label, `used/total` and the reset time.

## Reconnecting a provider (`gateway/connect.py`, `/gateway`, T2636)

A provider whose login expired (kilo-gateway, 2026-11-29: `testStatus: expired`, 401 "sign in again") stays out
of `free-best` until it is reconnected (T2625). Before T2636 that meant the OmniRoute dashboard and its admin
password. The board now does it on its own page, `/gateway`. The top bar's gateway icon links it and turns amber
while `free.counts.failing` is above zero.

- `GET /api/gateway/connections` (`contracts/gateway.schema.json`): every connection, failing first, then off,
  cooling and ok, by name within each group. A row has the same whitelisted fields as the strip: id, provider,
  name, auth (`apikey` or the OAuth kind), state, the gateway's `testStatus`, the cooldown end, the last error
  (failing or off rows only, 200 chars) and the last test. No key, masked or not, leaves the server. The reply
  also carries the dashboard URL for OAuth rows.
- `POST /api/gateway/connections/<id>/key` with exactly `{key}` (API-key rows only): the key must be one line with
  no spaces, 1 to 4096 characters. The board sends it to the gateway (`PUT /api/providers/<id>` `{apiKey}`) and
  then runs the gateway's own test. The key is never logged, stored or echoed.
- `POST /api/gateway/connections/<id>/test` with `{}`: runs the gateway's test again (any row).
- Both POSTs pass the usual Origin and CSRF checks and answer `{ok: true, connection}` with the fresh row. A
  refused request (unknown id, OAuth row, bad key, a key the gateway rejects) is `bad_request` with a reason that
  holds no key. An unreachable gateway is `upstream_unavailable`. A red test that answers non-2xx still returns
  the row, which says what is wrong.
- After a green test (ok or cooling) the board starts `omniroute-health.service` (`--no-block`), so the combo
  takes the provider back within seconds instead of on its 10 minute timer.
- OmniRoute's own test passes a logged-out kilo-gateway and marks it `active` every few minutes (T2638). So the
  gateway's health tick remembers each login it saw dead in
  `~/.local/state/omniroute-gateway/omniroute/dead_logins.json` (`TODOIMPL_OMNIROUTE_STATE` overrides the dir),
  and keeps it out of `free-best` until one real request through it answers. A provider in that file reads
  failing on this page and in `free.counts`, whatever its `testStatus` says. After a new key its row says the
  real request now decides: reload in a few seconds.
- OAuth logins still need the browser flow: their row has no key field, only a link to the dashboard.

The page loads once and on its reload button, and never polls (only a sign-in in flight is asked about, below). It
shows icons, names and ages, with the words in tooltips. A redraw keeps a half-typed key, and a click on a page with
no CSRF token sends nothing and says to reload.

### Getting a key (`gateway/keypages.py`, `gateway/signin.py`, `gateway/pkce.py`, T2639, T2640)

kuhy (2026-11-29): the row took a key but did not say where to get one; he wants every step the board can do done
by the board, and the rest made as short as possible.

- Every row carries `keyPage`, the page where that provider makes API keys (`keypages.KEY_PAGES`, each checked
  live on 2026-11-29; a provider not listed gets a web search for its key page). An API-key row shows it as a key
  icon that opens the page in a new tab; its tooltip names the site and the steps (sign in, create a key, copy it,
  come back, press paste).
- A paste button (only where the browser has a clipboard API: localhost and HTTPS) reads the copied key and saves
  it in one press, through the same `POST .../key`. An empty clipboard, one with spaces, or a browser that refuses
  the read sends nothing and says why.
- A row with `signIn` (kilo-gateway: Kilo's device-code sign-in, `keypages.DEVICE`, the same endpoint as
  OmniRoute's own kilocode login) needs no key at all. Its sign-in button opens a blank tab inside the click (so no
  pop-up blocker), and `POST .../signin` with `{}` asks Kilo for a code. The tab then goes to Kilo's approve page
  with the code already in the URL; the row shows an approve link (tooltip: the code) in case the tab was closed.
  kuhy signs in to Kilo there if needed and presses approve. That is the only step left to him.
- While a sign-in waits, the page sends `POST .../check` with `{}` every 3 s, and at once when its tab gets focus
  back. Each check asks Kilo once. Once the code is approved, the board saves the token as the connection's key
  (`connect.set_key`: the gateway's test, then the health unit after a green one) and answers `done` with the fresh
  row. A denied code, an expired one (Kilo's 10 minutes, or the board's own clock) or a server restart (the pending
  sign-in lives in memory) ends it with the reason and offers the button again. The token is never logged, stored
  by the board or echoed.
- OpenRouter signs in from the board too (T2640, `gateway/pkce.py`): its login has no device code but sends the
  browser back with a one-time code. `POST .../signin` carries `{back}`, the page's own origin. The board makes a
  fresh PKCE verifier and a `state` nonce, and hands the page the openrouter.ai sign-in link. The link carries
  the S256 challenge, the label `todoImplementer`, and a callback on this board: `http://localhost:<port>` on the
  PC (OpenRouter takes localhost on any port), or the public https origin on the phone. Any other origin is
  refused. kuhy approves on openrouter.ai, and the browser lands on `GET /api/gateway/signin/back`. The board
  checks the nonce and swaps the code plus verifier for a new key (`POST /api/v1/auth/keys`). It saves and tests
  the key like a pasted one, then sends that tab on to `/gateway`. The board tab's next check answers `done`. A
  callback with no code (cancelled), a wrong or used nonce, a late one (past 10 minutes) or a refused exchange
  saves nothing and says why. The verifier and the key never leave the server.
- Not automated: providers with no sign-in API (every other one, today) still need their key page, and a site's
  own login (Google, GitHub) is always kuhy's.

## Defaults chosen (not in the brief)

- The tracking route is a hash route on the board page, not a new page.
- `free` rides on `/api/usage`, which the strip already polls every 10 s; no new endpoint for it.
- The poll cadence is 30 s: every gateway call measured 3 to 240 ms on 2026-11-10 (the OpenRouter quota call is
  the slowest, 0.2 s).
- Worker logs are served as the last 64 KB, plain text, never cached.
- A child's live feed link opens the umbrella drawer: child runs are not board cards and have no SSE of their own.

## The weekly holds on the 7 d meter (`usage/hold.py`)

- Ticks at 90 % (medium and low cards start no plan turn) and 95 % (every plan turn stops), lit while held.
- Daily allowance (kuhy, 2026-11-28): window start is `seven_day.resets_at - 7 d`; day N (ceil of days elapsed)
  allows N/7 (14 %, 29 %, ...), whoever spent it. Above it no card starts a plan turn, high ones too, and a
  running chain stops at its next turn (`chain._hold`); it lifts when the next day starts. It outranks the 90 % hold.
- The mark `usage-hold.json` keeps every probe reading; the server adds `limit.weekly_allowance` (always, once a
  reading is known) and `weekly_hold: "allowance"`. The strip draws an allowance tick and the chip "held: allowance 14%".
- Human-made cards keep their start-first order when the hold lifts; the order is not touched.
