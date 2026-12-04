# Turns: lean turns (lean MCP, a python user site of its own, a lean first call)

Split out of `DOCS-turns.md` (model, effort, session, time limit, retries, kuhy's model pick, the watchdog, the context cap).

## Lean MCP (T1986)

Every turn, plan route and credit route, passes `--strict-mcp-config --mcp-config <json>`, so none of kuhy's user,
project or plugin MCP servers start (about 500 MB per session; 25 sessions froze the PC). The json holds nothing,
except the driver of the repo kind: Flutter adds flutter-web-drive, Godot godot-mcp-runtime (`runner/mcpconf.py`).
The definition comes from `~/.claude.json` (a restored server), else `~/.claude/mcp-parked.json`; a server kuhy
does not have is skipped silently. The board's own tasks need no MCP: sessions tick through the repotask CLI.

## A python user site of its own (T2495)

Every turn gets `PYTHONUSERBASE=<run dir>/userbase` (`runner/userbase.py`, set in `claude.options`, so the plan
route, the credit route and the free workers all inherit it). A worker's `pip install -e .` or `pip install --user`
lands there, never in kuhy's `~/.local/lib/python3.X/site-packages`, which the live lock services run from.
The run's cleanup deletes it with the run. For each `pythonX.Y` kuhy's base has a site for, the turn's site dir holds
`todoimpl-userbase.pth` (`_todoimpl_userbase.add(<real site>)`, `runner/userbase_site.py`; it also moves the turn's
editable finders before `PathFinder`, T2502): the real packages stay importable and the real
editable installs still resolve (`.pth` files work only from a site dir, not from PYTHONPATH), and a package the
worker installs shadows the real one inside that turn only. A `PYTHONUSERBASE` the server already has is taken as kuhy's.
A turn also drops the server's venv (`VIRTUAL_ENV` and its `bin` on `PATH`, `runner/venvless.py`, T2500), so a
worker's `python3` is the system one that reads this base, and `uv pip` never writes into the live server's venv.
Not covered: the gate and deploy commands (`clean_env`; a repo's deploy script installs into the real site on purpose),
`--target`/`--prefix`, `pipx`. Live turns keep the env they started with; new code applies from the next turn.

## A lean first call (kuhy's trial, 2026-11-28)

A board turn starts at about 850 input tokens (measured: "Say hi." on Sonnet; the board's own prompt comes on top).
`runner/claude.py` offers Bash as the only built-in tool (it reads with `cat`/`rg` and edits with `sed`/heredocs;
no image viewing) and sets `LEAN_ENV`: no CLAUDE.md (the server still reads the deploy line from the file), no auto
memory, no git instructions, no billing line. The turn host (`runner/turnhost.py`) then starts `runner/trimproxy.py`
for its claude: a stdlib proxy on 127.0.0.1 that `ANTHROPIC_BASE_URL` points at. It drops the email notice and the
environment block (working dir, platform, shell, OS, model, date, two security lines) and shortens the Bash tool text,
moves a dropped block's cache marker to the block before it, and streams the answer back unchanged. The identity
line stays: without it the plan login answers 429. Turns routed elsewhere (a set base URL: the free gateway) are
left alone; `TODOIMPL_TRIM=0` turns the proxy off. Kuhy judges quality and total spend on real runs.

The board's own work-stage prompts (implement, fix, live check, live proof, resume, fresh) carry no standing rules
block and no inlined plan (kuhy, 2026-11-28: "drop them completely"): no grant, landing, 60 s steps, build lock,
phone, night, deploy-line or Claude Code block rules. What the board parses stays: the `Cn: done` self-check, the
`(kuhy)` approve ask, the `ask` block syntax and the end tag. A new implement turn's prompt fell from 12,320 to
1,041 characters (captured 2026-11-28). The plan stage dropped NIGHT too; the texts still live in `prompts/standing.py`.
