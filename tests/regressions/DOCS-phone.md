# Phone-last regressions

One row per bug, ids global and never reused. The row's test is named `test_t<N>_...`.

| Id | What went wrong | Test |
| --- | --- | --- |
| T1507 | adb states unauthorized and offline counted as an attached phone | tests/runner/test_runner_phone.py |
| T1508 | A hung or missing adb stalled the watcher or crashed it | tests/runner/test_runner_phone.py |
| T1540 | The board could not tell a phone wait from any other action Claude asked for | tests/board/test_board_phone.py |
| T1541 | A requeued phone run still showed as needing kuhy | tests/board/test_board_phone.py |
| T1825 | The Flutter driver hint pointed at deploying straight onto kuhy's phone | tests/prompts/test_kind.py |
| T1834 | A board session could install over, stop or launch kuhy's running workout app: the phone prompts never forbade a non-slot package | tests/prompts/test_phone.py |
| T2042 | app: the lock button threw "No MaterialLocalizations" (material_ui dialog under a flutter/material MaterialApp), so the phone could never enter the passphrase | app/test/ui/gate_test.dart `[T2042]` |
| T2081 | A spec card carrying an old `waiting_phone` showed "Plug in the Pixel" in Needs you although the Pixel was attached; a restart now drops it | tests/runner/test_runner_phone_attached.py |
| T2523 | Card c96b7ce5-0 wrote `- C9. (kuhy) ...`: `parse_criteria` kept `C9.` in front of the mark, so `kuhy_ids` and the sole-approve hash missed every dashed, colon, bare or bold head and an approval criterion so written shipped without kuhy's approve; and a phone-only ask past its two send-backs still rested on kuhy. One head parser (`parsing.HEAD`) now serves approval and crithash, and `devicework.to_claude` sends such an ask to a Claude live check or fix turn | tests/runner/test_t2523_kuhy_mark_forms.py, tests/runner/test_t2523_phone_ask_goes_to_claude.py |
