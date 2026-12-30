# His own sessions on the board (one view)

Split out of `DOCS-term.md` (cards as terminal sessions).

- The board shows each of his own open sessions as a card, and his recently done ones (`sessions/api.board_sessions`).
- They sit above the note cards, in a "Your sessions" group, by the same rules:
  - its claude is busy: Working, in Running;
  - its claude asks if it may run a command: Needs you (`DOCS-term-asking.md`);
  - its turn is over and hands him work, or has an `A:` or `Q:` tag: Needs you;
  - its turn is over with nothing for him: Says done, in Needs you, for him to check;
  - he closed it (Done, a `done` tag, or `yes we are done` as its last prompt): Done, in the Done column.
    Done shows the ones of the last 7 days, at most 100. A chain of handoffs shows once, as its newest session.
- A board card's own session never shows here: its cwd is in the run root, or it runs in a `ti-<card>` pane.
- The board and the app skip a test session. The phone gets no note of it.
  You start a test in `~/.cache/todoImplementer/test-sessions`.
  The server still finds it by its `id`.
- `board/sessioncards.py` builds them into `sessions` of `/api/board` (`$defs/session_card`).
- `sessions/where.py` tells where each claude runs from its parent chain in `/proc`:
  a pane of the board's tmux, or his terminal ("Terminator", "ssh", ...).
- The card opens a drawer: his transcript, a message box, Open, Copy, Move to board, Done, Delete.
  - Send (`POST /api/sessions/term`) never types into a terminal the board does not own.
    - In his own terminal, it takes the session over into the board's tmux (`sessions/takeover.py`).
      Details: DOCS-sessions-talk.md, "In his own terminal".
    - In a board pane: a paste and Enter, as for a card.
    - Its claude quit: `claude --resume <id> <text>` in a new tmux session `ti-s-<id8>`, in its cwd.
      From then on the board hosts it, with no `TODOIMPL_*` env, so the status hook stays off.
  - Open (`/open`) shows a board-hosted session in Terminator; Copy gives its attach line, else the resume line.
  - A session that made a file has two buttons on its board card.
    They call `/open` with `what`: `file` or `folder`. `DOCS-term.md` holds the rules.
  - Done (`/end`) marks it done; a board-hosted one is also ended.
  - Move to board (`/handoff`) makes it a todo task and starts its card, as the old `/sessions` page did.
    The server says no to a session it cannot move, and the drawer shows why.
  - Delete (`/delete`) moves its transcript to the trash. The first click arms it; the second sends it.
- His terminal `claude` runs in the board's tmux too, and comes back after a reboot: `DOCS-term-reboot.md`.
- New session (the terminal icon in the top bar, next to the + of New task) starts one: one repo, a model,
  a first prompt (`POST /api/sessions/new`, DOCS-sessions-talk.md). Its drawer opens once the board lists it.
- The `/sessions` page and its top-bar link are gone. `/api/sessions*` stays for the phone app.
- The phone app's board shows them too, in the same columns, in the picked sort like
  a card (`ui/board/session_card_tile.dart`; `DOCS-priority.md`, "The picked sort").
  A tap turns to its Sessions page and opens the session's sheet there: Send, Move to board, Delete;
  that page's + is New session.
- The board can know a session before the list does. The app then shows the board's facts.
- The card of a session that ends its work has a Done button.
- One tap on it moves the session to Done at once (`model/done_now.dart`).
- The app's Sessions sheet talks to a session in a board pane, a card's too: its Send is typed into the pane
  (DOCS-sessions-talk.md, Send). A claude in his own terminal is taken over first, and is grey only while it works.
