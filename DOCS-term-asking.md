# The card lets you say Yes or No to a command

A `claude` can stop and ask you if it may run a command.
This page shows how the card lets you say Yes or No.
`DOCS-term.md` holds the rest.

## You saw no buttons

- You wrote this on `2026-12-24`: `shows no way ofacutally granitng them`.
- You saw this on the card `2ed6252f-0`.
- The card told you that `claude` had asked, but it gave you no button.
- `claude` asks when it can't rule out that a command wipes files.
- It asks you this in `bypass` mode too.
- A `${(f)f}` in a command that just read files set it off.
- It waits `2` minutes, and then it picks No.
- Your message had to wait, and it set the clock back to `2` minutes.

## The board does this

- `term/asking.py` reads the command and the cause from the pane.
- The card shows both and moves to `Needs you`.
- The card has two buttons, `allow` and `deny`.
- Each button sends back a short code for the command as `ask`.
- The server checks that the pane still shows that command.
- Then the server hits the key for Yes or No.
- If the pane shows a new command or none, the server sends a `409`.
- So a late tap can't let a new command run.
- The board then reads the card once more and drops the buttons.
- If you send a message, the board hits No.
- Then `claude` reads your message at once.
- If you hit No and send no message, `claude` ends its turn.
- The card then says that `claude` needs your word.
- If the pane has no plain Yes and No, the card shows no buttons.
- The pane can cut off the top of a long command.
- Then the card puts `…` at the top.

## The shell asks you first

- You wrote this on `2026-12-25`: `i cant do anyhitng about it`.
- You saw this on the card `a5f05d17-0`.
- The card showed `[oh-my-zsh] Would you like to update? [Y/n]`.
- Your `zsh` asks you this each `13` days, before it starts `claude`.
- The board now sets `DISABLE_AUTO_UPDATE=true` for each pane.
- So `zsh` does not ask you there.
- `zsh` still asks you in your own windows.
- A shell can still ask you for a new `[Y/n]`.
- Then the card shows that line and the two buttons.
- The server hits `y` when you tap `allow`.
- The server hits `n` when you tap `deny`.

## Your own session asks you too

- You wrote this on `2026-12-29`: `shows in needs you but it seems to work on something`.
- You saw this on the card of your own session `b6f1e5cb`.
- `claude` had asked you if it may wipe files.
- It still had work to do.
- The board took this for the end of its turn.
- So the card showed you the tick of a done session.
- Now `sessions/live.py` tells `waiting` from `idle`.
- The card moves to `Needs you` and shows the command and the cause.
- The board can't read your own windows.
- So there the card just says that `claude` waits.
- If you send a message, the board hits No.

## Your own session has the buttons too

- We asked if your own sessions should get the two buttons too.
- You wrote this on `2026-12-29`: `yes`.
- You tap the card, and its sheet shows the two buttons.
- The sheet shows the whole command and the cause.
- You scroll a long command.
- The app sends `POST /api/sessions/answer` with `id`, `ask` and `allow`.
- The phone sends it as `session_answer`.
- `termsession.answer` checks that the pane still shows that command.
- Then it hits the key for Yes or No.
- If the pane shows a new command or none, the server hits no key.
- The app never keeps your tap for later when the phone has no net.
- You see the buttons just for a pane of the board.
- In your own window you still hit `1` for Yes.

## The app does this

- `prompt_buttons.dart` draws the two buttons.
- `session_prompt.dart` draws them for your own session.
- The button shows a wheel while the server works.
- `CardSheet.live` tells the sheet when the board has a new prompt.
- So the sheet shows the prompt at once.
