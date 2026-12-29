# The home screen shows what runs

`DOCS-native-app.md` tells more on the app.
kuhy chose this on 2026-12-29 (`7fedabfb-3`).
In 6 hours he checked the app 143 times.
Most of these checks read just the `Running` list.

## The widget shows counts and rows

- It shows the counts of `Running`, `Needs you` and `Done`.
- It shows one row for each card or session that runs.
- The row tells the step, as the card on the board does.
- The widget also shows the time of the last read.
- A tap on a count brings up that list.
- A tap on a row brings up that card or session.
- It makes no sound and shows no note.
- At night it shows a moon and hides the work.
- It needs `Android 12`.

## The app and Dart code read the board for it

`Widget.kt` draws it.
`lib/sync/home_widget.dart` tells it what to draw.

1. The app gives each new board to `BoardWidget`.
   `BoardWidget` draws it when he leaves the app.
2. `TICK` starts a read once a minute.
   It skips the read while the screen is off.
   It also skips the read while he looks at the app.
   `TICK` does not wake the phone.
3. The app reads the board if it still runs.
   If not, `WidgetBoard` runs `widgetMain` with no screen.
   `widgetMain` takes the sign-in and the key of the app.
4. `WidgetBoard` drops a read that takes `9 s`.
   He then sees the last board with its time.
   The next read makes a new start.
5. News from `DOCS-native-app-relay-wake.md` starts a read at once.

The PC sends no more than it did.
A push for each step would drain the phone.

## The app brings back the last tab

- `lib/shell/last_tab.dart` keeps the page and the list he saw last.
- The app shows them when it starts.
- A tap on the widget or a note beats the last tab.
- The PC page skips this, as its link names the tab.
