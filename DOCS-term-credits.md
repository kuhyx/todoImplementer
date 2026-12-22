# Cards spend the free credits now

On 2026-12-20 kuhy saw a gap: no card spent his free credits.
He wants the cards to spend them.
He needs them most when the plan's day cap holds the cards.
He wants tmux and the credits both.

Since plan Step 3 each card runs `claude` in tmux, so no card spent credits.
The credits pay the SDK bill. They never pay the bill of the `claude` CLI (`DOCS-credits.md`).

## The board picks the route

- `term/driver.session_line` picks the route at each start and resume.
  - It picks one for each new card and each Send.
  - It picks one when the board brings a card back after the PC starts.
- The board runs the SDK REPL in `ti-<card>` when these checks all pass:
  - the board finds the SDK `venv` and can read the key;
  - `credits.route.choose` must say `credits`: they are on, and the cap has room.
- When a check fails, the pane runs his `claude` script, as it did.
- `state.extra.route` holds the pick: `credits` or `plan`.
- The REPL reads the key from its file.
- So no line in the pane shows the key.

## The REPL runs the card's turns

- Two files hold its code: `term/creditrepl.py` and `term/creditio.py`.
- The pane runs `<sdk python> -m todoimpl.term.creditrepl --root --card --run-dir`.
  - The board may add `--pin`, `--resume`, `--text` or `--prompt-file`.
- It drives a `ClaudeSDKClient` with his user, repo and local config files.
  - It gets the Claude Code prompt and tools.
  - It runs the pinned model, or else the `credits_model` pick.
- His hooks run, so the state hook writes `term.json`, as `claude` does.
  - The SDK sets `CLAUDE_CODE_ENTRYPOINT=sdk-py`, which his Stop hooks read as headless `claude -p`.
  - `~/.claude/hooks/lib/headless.py` treats a session with `TODOIMPL_RUN_DIR` as interactive, so the card
    gets the same Stop hooks as his terminal ("are we done?", push asks, manual steps; kuhy, 2026-12-20).
- The SDK writes no `turn_duration` line in its transcript.
  - So `term/status` ends an SDK turn at its Stop hook line.
  - That line must have no `hookErrors`, and no chat line may come after it.
- The keys do these things:
  - The `Enter` key sends the line.
  - A paste makes one message, so the board's Send works.
  - The `Escape` key stops the turn. `/model <id>` sets the model.
  - `/effort <level>` sets the effort (the board's effort picker types it). The client reconnects on the session.
  - `/plan` hands the session to the plan. `/exit` ends it.
  - A message waits for the end of the turn it came in.
- The pane shows each text that Claude writes.
  - It shows one line for each tool call and one for its `result`.
  - At each turn's end the pane shows the turn's cost.
  - It shows the week's spend too.

## The ledger logs the cost of each turn

- Each turn writes a ledger line with role `term` and route `credits`.
  - The CLI sums the cost so far.
  - The line takes the sum of the last turn off that sum.
- While a turn runs, `<root>/credit-live/<card>.json` holds its cost so far.
  - It counts each API message at list price.
  - The file holds the REPL's `pid` too.
  - `credits.live.costs` adds the cost to the pace while that `pid` lives.
- A REPL may make the ledger file grow.
- Then the board reads the ledger file once more.

## The REPL hands the card to the plan

Then the REPL runs `zsh -ic 'claude --resume <session> ...'` in its own pane.
The same transcript goes on, so the card keeps its work.
The REPL makes this switch in these four spots:
- Before a turn, the credits have no room.
  - The cap, the switch, used-up credits or a bad key can stop them.
  - Then `claude` gets the message that he sent.
- The spend hits the cap while a turn runs.
  - The REPL stops the turn, and `claude` gets a note to go on.
- The API turns the call down, for the balance or used-up credits.
  - The REPL marks the credits off or used up, and `claude` gets the message.
- He types `/plan` and hits the `Enter` key.

From then on the card's pane runs his plain `claude` script.

The CLI may also run a turn by itself, from queued input.
- A resumed session can answer a stale task notification first and then run the board's note as a second turn.
- `term/creditdrain.py` reads those turns while the REPL waits for him, so they show in the pane.
- When the API turns one down, the session goes to `claude` at once with a note to carry on
  (kuhy, 2026-12-20: d4ce7675-0 sat at an idle prompt after a reboot until his next message).
- Only a turn's own messages (Claude's reply, a tool result) count as a running turn.
  - A system or hook message between turns used to count too.
  - Then his message waited for a turn that never came, and never ran.
  - kuhy, 2026-12-22: 1a0b134a-0 and 00b221a0-0 sat a day like that after the reboot.
- A turn that sends nothing for 10 minutes while his message waits gives up.
  - The session and his message go to `claude` on the plan.

## The context cap goes on on the credits

- His context gate stops a session at 120k and starts a new one from a handoff.
- In a card's pane it used to open a tmux window with plain `claude`, which runs on the plan.
  - kuhy saw no credits move on 2026-12-20 while that window worked.
- The REPL now gives the SDK `CC_CONTINUE_HANDOFF_DIR=<run dir>/handoff`.
  - Then the gate writes only the handoff and opens no window.
- After the turn the REPL finds `auto-<session>.md` there.
  - It opens a new SDK session on the credits with `Implement <handoff>`.
The next start or resume picks the route once more.

## A smoke test proved the REPL works

- On 2026-12-20 a Haiku REPL ran a test in a `tmux -L` box.
- A prompt, a message from the keys, and `/exit` each made a ledger line.
- Each line had route `credits`.
- `/plan` ran `claude --resume` in the same pane.
