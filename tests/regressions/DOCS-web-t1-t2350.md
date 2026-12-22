# Web regressions, T1 to T2350

Ids are global and never reused; the row's test is titled `[T<N>] ...` (Flutter) or `def test_t<n>_...` (pytest).

This file holds the rows with ids T1 to T2350 only; the newest rows (T2351 and up) and the list of every range are in `DOCS-web.md`.

| Id | What went wrong | Test |
| --- | --- | --- |
| T1816 | A Claude question asked after every spec question was answered opened on Activity: the old answered spec cards hid it, and its ❓ cards never reached the page | tests/board/test_board_asks.py |
| T2220 | The app's card sheet shows the card's model and draws the `model` action as chips (default as a glyph, the pin selected); a tap sends `task_model {model}`, the action bar no longer offers it as a bare glyph | app/test/ui/model_picker_test.dart |
| T2310 | The app's live-feed tab spun forever on every card: the production relay was built without the RTDB listen, so `live/{card}` (the relay does keep the last 200 events, idle cards too) never reached it; the relay now listens, and a feed with no first read after 5 s, or an empty one, shows an empty-state glyph (the live feed went in 2026-12; the test still checks that the production relay wires the real rev watch, which merges need) | app/test/sync/services_test.dart |
| T2313 | The detail page's `task_detail` request had no timeout, so its spinner hung forever when the PC worker was down (a refused first load spun too); the request now gives up after 15 s as a retryable `timeout`, the page shows the failure glyph as a retry button, and the spinner names its wait (the PC glyph, "Waiting for the PC: card detail") | app/test/ui/detail_wait_test.dart, app/test/sync/rtdb_relay_extras_test.dart |
| T2314 | The card sheet's spec-answers action sent `task_detail` with no timeout, so its busy spinner hung (and every other action stayed locked) when the PC worker was down; it now gives up after the detail page's 15 s as a retryable `timeout`, shows the failure glyph and re-enables the action, which is the retry | app/test/ui/card_sheet_wait_test.dart |
| T2330 | The app had no `[Image #N]` rules, so its tags could drift from the page's: a tag now lands at the caret with a space on each side unless one is there, removing image N renumbers the later tags, and only png/jpeg/webp/gif first bytes (the server's) count as images | app/test/ui/image_tags_test.dart |
| T2331 | The app could not attach images; a phone photo inline in one sealed relay request would pass RTDB's 10 MB string cap: each image is now shrunk to fit 6 MB and a 4.5 MB total, at most 8, and a refusal is named by its glyph (type, size, count, picker failed) | app/test/ui/image_attach_test.dart |
| T2333 | The card sheet's Send to Claude sent text only; it now takes the same image row as the drawer page | app/test/ui/send_upload_failed_test.dart |
| T2334 | The app's New task sheet took no images ("needs a JPEG encoder"); the details box now takes the image row and `new_task` carries `images` (image_picker re-encodes on the phone) | app/test/ui/send_upload_failed_test.dart |
| T2335 | A refused image or a failed picker or camera left no trace; the row shows the reason's glyph in red, the reason as screen-reader text | app/test/ui/send_upload_failed_test.dart |
| T2336 | Eight chips and the keyboard must not push the send button under the keyboard in the New task sheet or the card sheet (Pixel 6a, 300 dp keyboard) | app/test/ui/send_upload_failed_test.dart |
| T2337 | A slow pick or a big paste being shrunk showed no sign of work, so the row looked dead for seconds: a loader naming the wait stands in the reason glyph's place while any image is added | app/test/ui/send_upload_failed_test.dart |
| T2338 | CI's app coverage gate missed T2330 lines: the real `pickImages` (gallery, camera, cancel) ran in no test, so the app job stood at 3375/3383 and no release APK was built | app/test/ui/pick_images_test.dart |
| T2339 | The note box on a card's DetailPage and the card sheet put the gallery and camera buttons below the text field, in the scrolling page, so on the phone they fell off the bottom until kuhy scrolled: the buttons now share one row with the text field and the send arrow, the DetailPage pins the box under the tabs, and chips sit in a strip above that row | app/test/ui/note_row_layout_test.dart |
| T2348 | The app's board strip showed a piggy beside the credits switch that said nothing, and the plan usage limit was nowhere on the board: two rings now show the fuller plan window (from `snap/usage`) and the week's credit spend against the cap, red at the limit; a tap shows the numbers and resets | app/test/ui/usage_gauges_test.dart |
| T2349 | The app's add task was a half-height sheet: it is now a full-screen page whose text box fills the space | app/test/ui/new_task_page_test.dart |
| T2350 | The app's add task had a title field kuhy does not need: the first line of the text is the title | app/test/ui/new_task_page_test.dart |
