"""Auto-ship: a run started with `auto_ship` on a done_check note ships itself once every check is green."""

import subprocess

from runnerfakes import Env, sh


def test_the_push_shim_still_refuses_a_non_local_remote(world: Env) -> None:
    repo = world.tmp / "probe"
    repo.mkdir()
    sh(repo, "git", "init", "-q")
    out = subprocess.run(
        ["git", "push", "https://github.com/kuhyx/demo.git", "HEAD"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    assert out.returncode != 0
    assert "refused" in out.stderr
