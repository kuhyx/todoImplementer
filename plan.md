## Approach
Fix todoimplementer: nolimit.red the no-limit runner found 'make fast' red (gate): make it green [nolimit-]

Error detail: `make fast` failed at `web-lint` (Error 143 / terminated) because
`web/src/gateway/app.ts` line 30 used `navigator?.clipboard?.readText`, which ESLint
flagged (`'navigator' is not defined` / unnecessary optional chain) since the Node
tsconfig has no DOM lib.

Fix: guard the DOM access with `typeof navigator !== "undefined" && "clipboard" in navigator`
before touching `navigator.clipboard.readText`, so `canPaste` returns `false` in Node
and stays correct in the browser. Behaviour unchanged (returns false where clipboard
is unavailable, true only when the real Clipboard API exists).

Acceptance:
- C1. `make fast` web-lint step passes (0 errors); I ran `pnpm --dir web run lint` and it reports
  "Result (265 files): 0 errors / 0 warnings / 0 hints".
- Python test failures (`git push` exit 128, no origin in temp repos) are pre-existing
  environment issues on a clean tree, unrelated to this web-lint error.
