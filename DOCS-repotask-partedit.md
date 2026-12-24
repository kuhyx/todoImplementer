# kuhy can edit a part before the run gets to it

`DOCS-repotask.md` has a link to this file.

kuhy wrote this wish in note `856c0f0a`: `edit a note if it is in backlog before it is ran`.
Each part has an `edit: {enabled, reason}` field (`board/partedit.py`).

- A card at rest (`backlog`, `yours`) lets kuhy edit each part but `held` ones.
- A live run holds the first part it still owes.
  These states hold it: `queued`, `working`, `paused`, `gate`, `needs_you`, `cancelled`.
- Then kuhy can edit only the parts past that one, and the `human` ones.
- kuhy can not edit a ticked part: a `built` or a `done` one.

The web drawer and the app's card sheet show a pen on each part.
You see the parts above the transcript, in the drawer and in the sheet.
Two commits took this list out on 2026-12-14: `a100220` and `9f8efc6`.
We put the list back on 2026-12-15 (kuhy: "fix it").
A locked pen shows why kuhy can not use it.
The pen sends `{part, title, body}` to `POST /api/task/<card>/part-edit`.
The app sends it as the `task_part_edit` kind.
The route checks the same flag first.
It then writes just that one part through `TodoClient.edit_section`.
It fails closed when the part moved or closed.
It fails closed on text with a new `## ` line or a code fence.
At the end it sends back the card, read fresh.
`GET /api/task` adds each part's `body`, the start text of the form.
The board does not send that text.
`ItemView.update_task` still says no to a `title` or `body` edit through a card.
