# Card sessions put their Android app on kuhy's app store

`DOCS-term.md` tells how cards run as tmux sessions; this page adds one part.

## kuhy wants a store of his own

kuhy wrote part `91056a87-0` on 2026-12-16.
In it he wants his own play store with his apps.
Each card's session should add the last build of its Android app.

- The repo `kuhyx/app-store` holds the store, and `~/src/app-store` holds a copy.
- `scripts/store.sh` puts a build on the shelf, a folder on the `dufs` cloud.
- The web shows the shelf at `https://kuhy-cloud.duckdns.org/apps/`.
- The phone app `App Store` (`com.kuhy.app_store`) lists the shelf.
- It puts each app on the phone and gets each new build.
- The `README.md` of that repo tells the rest.

## The first prompt tells the session how

- `term/appstore.py` adds a short block to the first prompt of a card.
- `term/driver.prompt` calls it with the folder the session works in.
- The block names the command: `~/src/app-store/scripts/store.sh release <app dir> --detach`.
- The session runs it once it has pushed a change to the app.
- `systemd` runs the build in the back as a job.
- The session reads its log until the log says `on the shelf`.

The prompt gets the block in one case:

- The disk holds `~/src/app-store/scripts/store.sh`.
- The folder holds a `Flutter` app with an `android/` folder.
- The check tries the folder, `app/`, and each folder one step down.
- `store.sh` tries the same spots.
- The app has an `applicationId` that starts with `com.kuhy.`, `dev.kuhy.` or `com.kadonoakari`.
- The shelf takes no other package.

`APP_STORE_SCRIPT` points the check at a fake script in tests (`tests/term/test_term_appstore.py`).
