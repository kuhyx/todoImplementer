# The board has a cap for each day

This doc sets how much of the week the board may use each day.

- kuhy set a cap for each day on 2026-11-28.
  The week starts at `seven_day.resets_at - 7 d`; day `N` rounds the days gone up.
  By day `N` the board may use the share of days `1..N`, in all.
  Past that cap no card starts a plan turn, high ones too.
  `chain._hold` stops a chain at work before its next turn.
  The cap lifts when the next day starts, and it beats the `90 %` hold.
- Each day of the week adds `19 %` of the week.
  The days `Tue`, `Wed` and `Thu` add half that.
  kuhy chose this on 2026-12-07.
  The week counts as `5.5` days, and `ceil(100 / 5.5)` gives `19`.
  When the week starts on `Fri`, the board may use `19, 38, 57, 76, 85.5, 95, 100 %`.
