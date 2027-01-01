# The board reads each session

This page shows how the board picks `Working` or `Needs you`.
`DOCS-term.md` holds the rest.

## The board picks a kind

`term/status.py` picks the first kind that fits.

| Kind | When | Card state |
|---|---|---|
| `ended` | the `claude` in the pane has quit | `Says done` |
| `cut` | a kill hit it, and it starts again by itself (`DOCS-term-reboot.md`) | `Working` |
| `blocked` | no hook ran in the first `30` seconds | `Needs you` |
| `blocked` | the old `claude` quit, and the next one waits for his word | `Needs you` |
| `needs` | he has sent it no word yet | `Needs you` |
| `lost` | the board finds no transcript `30` seconds after the start | `Needs you` |
| `permission` | the pane asks if it may run a command (`DOCS-term-asking.md`) | `Needs you` |
| `limit` | the turn hit the plan limit | `Paused: plan limit` |
| `needs` | he owes it a step, and one command runs for `3` minutes | `Needs you` |
| `working` | no `turn_duration` came since the last prompt | `Working` |
| `working` | a job or a peer woke Claude, and that turn runs | `Working` |
| `working` | the transcript grew in the last `10` seconds | `Working` |
| `working` | an agent still runs | `Working` |
| `working` | a shell still runs, or a `timer` waits | `Working` |
| `working` | a new session picks up the work (`capped.pending`) | `Working` |
| `needs` | an API error ended the turn, and no job wakes Claude | `Needs you` |
| `needs` | the turn is done, and its last words to him give him work | `Needs you` |
| `finished` | the turn is done, and it gives him no work | `Says done` |

- For `blocked` and `lost`, the card shows the text of the pane.
- `8c36dae9-0` showed `Says done` at `Trust this repository?`.

## The hook lists what still runs

- Each `Stop` tells the hook which jobs still run.
- The hook saves that list in `term.json` as `background`.
- The board trusts the list more than the pane.
- `2 background tasks` can mean one shell and one `timer`.
- `2ed6252f-0` gave him three steps on `2026-12-27`.
- It still showed `Working` for `38` minutes.
- The pane keeps `Waiting for 1 background agent` when the agent has quit.
- An agent keeps the card at `Working`.
- A shell keeps it there for `20` minutes.
- A `timer` keeps it there till it wakes Claude.
- The board skips the shell and the `timer` when Claude asks him for help.

## Claude ends the turn

- The board drops the plan limit when Claude writes once more.
- A job that ends wakes Claude with a prompt he did not type.
- A hook can block that prompt, and then Claude stays at rest.
- A `Stop` hook that makes the turn go on keeps the card at `Working`.
- A handoff in the same pane keeps it there too.
- An API error ends a turn with no `turn_duration` and no `Stop`.
- `6cf0c979-0` showed `Working` for 5 hours on such an error, and `Done` was off (`2026-12-29`).
- `term/needs.py` reads his work out of the last words.
- A `Stop` hook can ask Claude `Are we done now?`.
- Claude then writes its last words to the hook.
- So the board reads the words before them too (`lastturn.said`).
- `ed136740-0` asked him for his `PIN` on `2026-12-28`.
- Then it told the hook `when he unlocks it`.
- The card showed `Working` for `14` minutes.
- A hook can make Claude write the steps again.
- Then the board reads just the new steps.
- Claude can also write `nothing you need to do`.
- Then the board drops the old steps.
- We took its rules from `~/.claude/hooks/manual_steps_stop.py`.

## Each card tells its step

- He had to click on a card to see its step (`d169c86d-0`, `2027-01-01`).
- So each card at work now shows one line, such as `3/7 running tests`.
- A thin bar shows how far the plan is.
- The board tells each session to write `Step 3/7: running tests`.
- Claude writes that line at the start of each step (`term/step.py`, `TOLD`).
- The board puts that text in `term-system.md`.
- kuhy does not see that text.
- With no plan, the line shows the last thing Claude did.
- Then it has no bar.
- A new message from him ends the old plan.
- His own sessions do not get that text.
- So they show the last thing they did.
- A card that waits has no step.
- It shows its `current` line.

## A click at the top shuts the card

- He missed the small bar at the top 22 times (`d169c86d-1`).
- Now a click in the top `100 px` shuts the card (`app/lib/ui/board/card_top.dart`).
- The `X` at the top right does the same.
- A button there still does its own job.
- The card does not take a click in its first `300 ms`.
- So two fast clicks do not shut it.
