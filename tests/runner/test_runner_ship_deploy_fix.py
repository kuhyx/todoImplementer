"""T2050: a deploy that is red after the push goes to a bounded fix turn before kuhy is paged."""

from todoimpl.prompts.standing import DEPLOY
from todoimpl.runner.deploy import DeployFailedError

FAIL_LINE = "FAIL -- app_errors changed after app-errors-v0.1.0: bump its version and release it"


def test_t2050_the_error_names_the_fail_line_even_when_the_tail_is_long() -> None:
    noise = "\n".join(f"health check line {n}" for n in range(200))
    err = DeployFailedError.build(3, f"{FAIL_LINE}\n{noise}")
    assert FAIL_LINE in err.text
    assert err.text.startswith("pushed, not deployed: deploy failed (exit 3)")
    assert "Fix it yourself: bump and tag the changed package, push, redeploy" in err.output


def test_t2050_the_deploy_standing_prompt_makes_a_bump_and_release_check_the_sessions_job() -> None:
    assert "changed after" in DEPLOY
    assert "bump the version" in DEPLOY
