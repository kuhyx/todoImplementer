# The night run tests the code of each repo

kuhy wants no checks on GitHub (2026-12-24).
So this PC runs the full tests of each repo at night (`packages/board`, `T2694`).
`nolimit-nightly.timer` starts the run at 23:30.

- The run puts 8 repos in line at once.
- The build queue still caps how much runs at one time.
- It shares its folders with the free runs.
- Each repo has a lock (`worktree.exclusive`). It keeps the two runs out of the same folder.
- The run makes no commit, and it sends no code to GitHub.
- The run drops the build files of each repo after its tests.
- The run keeps the installed packages of each repo.
- It reads `CLAUDE.md` and takes the `nightly` line, else `gate`, else `test`.
- It runs just the first code part of that line.
- Each run gets a fresh copy of the repo.
- It also runs `scripts/check_repo_contract.sh` when the repo has one.
- A repo with no such file gets just the look check (`component_styles.py` in `utils`).
- It runs `scripts/check_agent_ready.sh --strict --install` in the same way.
- Each step gets `45 min`, `4 GB`, and half the `CPU`.
- Each repo has its own `4 GB`. No other repo can use it.
- The run puts its loose files on the disk (`/var/disktmp`).
- It keeps them out of `/tmp`, since that would use up the `4 GB`.
- A step that fails makes a `ticket`, and a green run ends it.
- A green commit gets a rest of 7 days.
- The run first tests the repo with the most days since its last test.
- It starts no new repo when 6 hours have passed.

`<run root>/nolimit-nightly.json` shows how each repo did.
`journalctl --user -u nolimit-nightly` shows the log.
This line tests one repo now:

```sh
scripts/nolimit_nightly.sh <repo>
```

A Claude session stops each step at `60 s`.
The run then shows `cut` for the repo.

- `cut` means that the run did not test all of the repo.
- It makes no `ticket`, and it ends none.
- The file keeps the last state of the repo.
- The session can run each part of the `nightly` line on its own.
