# `TodoImpl` takes a new build while you use it

`DOCS-native-app.md` tells more on the app.
On `2027-01-01` `kuhy` wrote this:

```
make it so it updates even if app is in use and it does not break the use
```

Android has to stop an app to put a new build in.
So the app picks a calm time, and then shows you the same page.

## The store asks the app for a calm time

- `app-store` asks the app through `com.kuhy.todo_implementer.store` (`Still.kt`).
- The app gives a yes when you have not touched it for `15 s`.
- If you type, the app gives a no.
- If a stop would lose a part of the page, it gives a no.
- The app gives a yes `60 s` from the time you leave it.
- On a no, the store asks the app once more, for `60 s` in all.
- Then the store tries the app once more in `5 min`.
- The app talks to no one but `app-store`, and checks its key.

## Some parts make the store wait

- The form for a new task makes the store wait.
- A sheet with no name of its own makes it wait too.
- A list makes it wait while you search it or pick from it.
- A card makes it wait once you tap in it.
- The app saves the draft of a note at each key press.

## The app shows you the same page

- `app/lib/shell/place.dart` keeps the card, session or note that you read.
- It keeps your place in each list, and the page you turned to.
- `LastTab` keeps the tab and its part of the board.
- `Focuser` starts the app, for Android does not let the store do it.
- If you had left the app, `Focuser` does not start it.
- The app reads the kept place at the first start of a new build.
- The app drops a place that it kept for more than `30 min`.
- The app stops all moves of a list when you touch the screen.

## A new page must tell what it holds

- A page calls `place.holds` while it holds a thing that a stop would lose.
- A sheet needs a name in `page_address.dart`, or it makes the store wait.
