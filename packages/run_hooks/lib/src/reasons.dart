/// What a refused session reads. The Python hooks and `runner/pi/guard.ts` say
/// the same.
library;

/// For a call that asks for the background.
const String kUseRunJob =
    'A session never runs a job in its own background: start it with the '
    '`run_job` tool (peer MCP server), which ends your turn and resumes '
    'you with the exit code and output tail.';

/// For a command that waits.
const String kWaits =
    'Refused only because this command waits (`sleep`, `tail --pid` or '
    '`inotifywait`); nothing else in it was refused, and no sandbox '
    'blocked it. Drop the wait and run the rest: start a service in one '
    'call (e.g. `systemd-run --user --unit=NAME CMD`, or `CMD >log 2>&1 '
    '&`) and check it is up in your NEXT call; run a long job with the '
    '`run_job` tool.';

/// For a command that deletes what every repository shares.
const String kSharedCache =
    "Refused: this deletes a cache that every repo on kuhy's machine "
    'shares (pub, Flutter, Gradle, Maven, npm, cargo, pip, pnpm, fvm), and '
    'other builds read it right now. Delete only paths inside your '
    'worktree (build/, .dart_tool/, node_modules/). If the shared cache '
    'itself is broken, say so in your answer and name the path; for a '
    'clean fetch of your own, point the tool at a cache in the worktree '
    r'(e.g. PUB_CACHE=$PWD/.pub-cache, GRADLE_USER_HOME=$PWD/.gradle-home).';

/// For a command that sets the author of commits.
const String kIdentity =
    'Refused: `git config user.name/user.email` in a worktree writes '
    "kuhy's checkout's .git/config (worktrees share it), so every later "
    "commit there would carry that author. Commits take kuhy's own "
    'identity as they are; if a scratch repo needs one, pass it per '
    'command: git -c user.name=... -c user.email=... commit.';

/// For a turn that ends over its own job.
const String kJobRuns =
    'A job of yours still runs in the background. Stop it (kill it) and '
    'start it through the `run_job` tool (peer MCP server): it ends your '
    'turn and resumes you with the exit code and output tail. Never wait '
    'on it.';
