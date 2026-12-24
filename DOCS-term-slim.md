# The slim sheet in the phone app

Part of `DOCS-term.md`. A card that takes messages opens slim, and so does a session's sheet.

- kuhy (2026-12-22): "bottom bar should be one line even on mobile top bar should hide everything wxcept claude reponses and thinking".
- It shows Claude's replies and thinking, a message not yet read, and a spinner while the turn runs.
- The bar is one row: attach (gallery, camera, files), the box, send, more. A failure's glyph shows in that row.
- More opens the model and effort chips, the card's actions and the show-all toggle.
- A finished card says "says done: check it" on top, and a card stuck at a dialog or a permission prompt says so there: Claude's words do not (`CardWhy`, 21b9c44a-0).
- A dot on more means that the card needs him, or that a session's turn failed or went on elsewhere.
- Show all brings back the title, meta line, needs, parts, prompts and tool rows (`app/lib/ui/sessions/slim_bar.dart`).
- A card with no session, or whose detail never came, keeps the full form (`app/lib/ui/board/card_sheet.dart`).
- `DOCS-term-asking.md` shows how the card lets you say Yes or No to a command.
