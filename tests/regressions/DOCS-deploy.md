# Deploy regressions

One row per bug, ids global and never reused. The row's test is named `test_t<N>_...`.

| Id | What went wrong | Test |
| --- | --- | --- |
| T502 | run.sh ran xdg-open attached to its stdout, so the browser held the terminal: run.sh never returned and the browser log flooded it | tests/deploy/test_deploy_run.py |
| T1857 | The credit route needs the Agent SDK, which the stdlib-only server cannot carry: deploy.sh creates its own venv once and applies the exact pin from deploy/requirements-sdk.txt | tests/deploy/test_deploy_script.py |
| T1858 | The missing-tool deploy test put the real /usr/bin on PATH, so it failed once uv was installed system-wide; it now builds its own system bin without uv | tests/deploy/test_deploy_run.py |
| T1859 | deploy.sh under systemd-run had no ~/.local/bin on PATH, did not find uv and ran `sudo pacman -S uv`; it now looks in the per-user install dirs first | tests/deploy/test_deploy_run.py |
| T1906 | The board unit was `Restart=on-failure` with the default start limit and deploy never checked lingering, so a stray SIGTERM or a boot before login left a multi-day run without its server; the unit is `Restart=always` with no start limit and deploy turns lingering on | tests/deploy/test_deploy_script.py, tests/deploy/test_deploy_static.py |
| T1987 | Ship read the deploy line with `git show HEAD:CLAUDE.md`, which for a CLAUDE.md that is a git symlink to AGENTS.md returns the link text, so Ship failed "declares no deploy: command" (leetcode-guard, todo-app); `command_of` now follows in-repo symlinks at HEAD | tests/runner/test_runner_deploy_link.py |
| T2044 | A Ship that deploys this board restarts it, and the server took ~29 s to answer /version against deploy.sh's 60 x 0.5 s budget: a miss failed the deploy, and the resumed Ship relaunched it, restarting the board again until its resumes ran out; the default is 240 looks (2 min) | tests/deploy/test_deploy_script.py |
| T2400 | The slices throttled with `MemoryHigh`, which froze every card at once. The board slice has no `MemoryHigh`; the prefix drop-in `todoimpl-.slice.d/50-card-cap.conf` hard-caps each card (`MemoryMax` 10G, `MemorySwapMax` 2G) and `scripts/deploy.sh` installs it before the reload | tests/runner/test_runner_cardslice.py, tests/runner/test_runner_slice.py |
| T2474 | `make fast` failed once with exit 141 in test_handoff_prints_url_when_xdg_open_fails: its xclip stub exited without reading stdin, so under load `printf | xclip` (pipefail) hit SIGPIPE. Clipboard stubs now drain stdin like the real tool, and a guard test checks every one | tests/deploy/test_deploy_clip_stub.py |
| T2513 | On 2026-11-22 15:43-15:44 a Ship relaunched `bash scripts/deploy.sh` three times for one HEAD and each run restarted the board, cutting the Ship off again. deploy.sh now restarts only when /version is not HEAD, the board unit is not active, the preview unit is, or an installed unit file differs from deploy/; it still builds and checks /version. `--restart` or DEPLOY_RESTART=1 forces a restart | tests/deploy/test_t2513_deploy_skips_restart.py |
| T2693 | `./run.sh` tried to start the board on the wrong PC. | tests/deploy/test_t2693_deploy_on_the_standby_pc.py |
