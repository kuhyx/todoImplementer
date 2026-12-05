# Umbrella notes: the one-notes, `Tier: free` and `Tier: haiku`

Split out of `DOCS-umbrella.md` (note format, rounds, state, card, actions).

## `Tier: free`: the one no-limit note (T2623)

kuhy, 2026-11-29: every "Fix nolimit.red" task is ONE card, worked by free models on public repos. The errors loop
(`errors/onenote.py`) files each no-limit red (`<app>:nolimit-...`, `DOCS-nolimit.md`) of a public repo as a child of
one repo-less note, never as a repo part, and since T2641 a public repo's slow steps and heavy builds too. A private
repo's red goes on the private note (T2633, T2641, below):

```
# Fix nolimit.red: the no-limit runner's red steps
Umbrella: per-repo
Tier: free
Nolimit: all
- [ ] kuhyx/<repo> (<8 hex of sha1(signature)>)
## kuhyx/<repo> (<8 hex of sha1(signature)>)
<ticket title>

<ticket text>
```

- **One note.** Its id sits in `<run root>/nolimit-note.json`; lost, the repo-less listing finds it by title. The
  CLI makes it when absent (read back before anything moves onto it). A tick's new reds go on in one read-modify-
  write (`TodoClient.edit_body`, under the lock `tick_child` takes). A red an open child holds is never added twice;
  one seen again after its child was ticked gets a new child.
- **15 KB (T2647).** A child's text is capped at 1.2 KB when filed (`compact.trim_ticket`), and a ticked child keeps
  only its heading, title line and signatures (`compact.compact`, on every `edit_body`). A note the next child
  would push past 15 KB gets the header line `Full: yes`: `find` skips it, it drains what it holds (still a
  one-note to the fold), and a new note takes the rest. No child ever moves: its run id is its place.
- **The fold.** Each tick also moves every open no-limit child of another umbrella and every open no-limit part of a
  repo card onto it: box `[-]` (an umbrella with nothing open left is closed, its run rested at `done_manually`), or
  the part closed with "moved into <id>". A source whose drive runs, or a repo card mid-cycle, waits a tick. A red
  leaves its card only once the one note holds it. Merge (`DOCS-merge.md`) never takes a no-limit red as a member.
- **No manager.** A `Tier: free` round runs no Claude manager, free worker or round checks: each child gets verdict
  `direct` and goes straight to its own implement stage (`rounds._direct`). A public child is marked
  `free_first`: its turns take the free route even while the plan has room (`chain._first`, before any claim).
- **Never the plan (T2632).** A free child (`chain.free_child`: the `free_first` mark, or a `direct` verdict for a
  child first checked while the free harness or gateway was out) never runs on Claude and never rests on the plan
  limit. With the free models out it waits `FREE_WAIT` (300 s) as `paused_retry`, kind `gateway`, and asks again.
  A child left `paused_limit` from before the fix counts as that timer in `rest.pause`, so the umbrella does not
  rest for days (live 2026-11-29: 15 children, about 4.9 days).
- **Private reds stay off (T2633, `errors/offfree.py`).** The free models never run a private repo, so such a
  child could only wait for the plan here (herosi, 2026-11-29). The errors loop files a private repo's no-limit
  red on the private note (below). The fold never moves one in. A resting private child still on the note is
  dropped (`[-]`), so its ticket reads as gone and is filed anew on the private note. A private child mid-turn
  stays until it rests.
- **Width.** No ramp: up to `FREE_PARALLEL` (3) children work at once, each running its gate on this PC
  (`umbrella/cap.py`). A turn adopted after a restart never waits but counts (T2627), and it joins its repo at
  once (T2643): a sibling holding the repo while it waits for a slot no longer deadlocks the two. A fresh child
  that gets a slot while an in-flight sibling works its repo gives the slot back and waits for the repo; a resting child waits out
  its timer (`umbrella/rest.py`, T2625). While siblings work, the drive looks every `REVIVE` (30 s) for a resting
  child whose wait is over and starts it at once (`rest.revive`, T2634). Before that, a due child idled until the
  slowest sibling's turn ended (live: 28 `paused_retry` children, due up to an hour earlier).
- **A gateway failure is never the child's.** A child that ended `failed` on a free model's gateway error
  (`retry.FREE_BUSY`: a 401 from a logged-out member, a 429, a resting key) goes back to work once
  (`revive.gateway_again`, T2637). It rests due now on the stage it stopped in, with fresh crash and retry
  counts. The running drive starts it within `REVIVE`, and a drive's start or end or a server start does too. A
  second such failure stays `failed`, so there is no loop. Live: kilo-gateway's 401 failed daily-limits, sufler
  and plc-lab before that 401 waited on the retry ladder (545088e). Retry on the umbrella would also have reset
  every child that asked kuhy something.
- **What the free models failed, Haiku reruns (T2648).** kuhy, 2026-12-04: "free child that failed on the free
  models -> rerun on Haiku 5.5". A child `failed` on its own work (a free model's error, a gate red after its fix
  turns, a refusal, a red pre-push gate) goes back once, marked `haiku_rescue` (`revive.haiku_again`,
  `runner/haikurescue.py`): off the free route for good, its turns pinned to Haiku on the plan or the credits,
  its bounds fresh. A pushed child whose deploy failed stays. A second failure stays `failed`, so there is no
  loop. The card names what kuhy does per child: `[connect the phone]` for a deploy the phone is away for,
  else `[Retry]`.
- **Grows mid-drive.** Before closing, the drive reads the note again; a child added since is worked first.
- **Starts.** The errors loop starts it with reason `free` while `freeok.free_umbrella` holds (an open child of a
  public repo) and the gateway is up, past the usage gate; otherwise it waits for the gate like any ticket. A no-limit
  red is free-eligible (`marks.free_ok`); any other `Error-Signature:` keeps a card off free models (T2445).

## `Tier: haiku`: the one private note (T2641)

kuhy, 2026-11-30: "all that are NOT archived but are private should be handled by haiku model and combined into
one card". The same code (`errors/onenote.py`, `Kind` `PRIVATE`) keeps a second one-note, title "Fix private
repos' errors: Haiku works them", header `Tier: haiku` and `Private: all`, its id in `<run root>/private-note.json`.
Every error ticket of a private, not archived repo goes on it (any owner: `Sepci0/cleanup-plate` too); the fold
moves a private repo card's ticket parts (from a resting card, or from a card that waits with no drive and holds only
such tickets, which is then retired) and other umbrellas' private ticket children onto it, and `offfree.evict`
drops a public child from it. Like `Tier: free` it runs no manager (`rounds.direct_tier`) with up to
`FREE_PARALLEL` children at once, but no free model: each child skips the gateway check and runs on Haiku 5.5
(`repotask/ticketmodel.py`) on the plan or the credits, so the note waits for the start gate like any card.


kuhy, 2026-12-05 (T2659): a repo he does not own (owner not `kuhyx`, e.g. `Sepci0/cleanup-plate`) runs every
turn on Opus 5.5, automatic tickets too: over the ticket model, the Haiku rescue and the Sonnet escalation, never
the free route (`runner/foreign.py`). Only kuhy's own pick in the model picker wins over it.