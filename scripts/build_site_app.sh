#!/bin/bash
# Builds the public browser demo into app/build/site (~/src/utils/site_app).
# Never app/build/web: the live server serves that one.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../app"
# Gitignored and needed to compile; the demo never reads it (the night run does the same).
if [ ! -f lib/config/firebase_local.dart ]; then
    flutter pub get
    dart run tool/write_firebase_config.dart --placeholder
fi
flutter build web --release --no-wasm-dry-run --csp --no-web-resources-cdn --no-source-maps \
    --base-href "${SITE_BASE:-/apps/todo-implementer/}" --dart-define=SITE_APP=true \
    -o build/site
about='A board that takes a note through spec, plan, build, check and ship with your own coding agent. Kept in your browser.'
sed -i \
    -e 's|<title>todo_implementer</title>|<title>todoImplementer: notes to agents in six steps</title>|' \
    -e 's|content="todo_implementer"|content="todoImplementer"|' \
    -e "s|A new Flutter project\.|$about|" \
    build/site/index.html
sed -i \
    -e 's|"TodoImpl"|"todoImplementer"|g' \
    -e "s|Native board for todoImplementer\.|$about|" \
    build/site/manifest.json
find build/site -name '*.map' -delete
