# Permission regressions

One row per bug, ids global and never reused. The row's test is named `test_t<N>_...`. Ids T1600-T1699.

| Id | What went wrong | Test |
| --- | --- | --- |
| T1640 | Without a policy file the session argv changed | tests/runner/test_runner_policy.py |
| T1641 | The policy file did not set mode, dirs, hooks and deny | tests/runner/test_runner_policy.py |
| T1642 | A null deny dropped the built-in deny list or the read-only role lost its deny | tests/runner/test_runner_policy.py |
| T1643 | An invalid policy file loosened or broke a run instead of warning | tests/runner/test_runner_policy.py |
| T1644 | An unreadable policy file crashed the turn | tests/runner/test_runner_policy.py |
| T1660 | The permission card hid its command or broke the contract | tests/service/test_service_permission.py |
| T1661 | Go did not run the command and rerun through the scheduler | tests/service/test_service_permission.py |
| T1662 | A failing Go command lost its output or reran anyway | tests/service/test_service_permission.py |
| T1663 | Done, rerun did not rerun | tests/service/test_service_permission.py |
| T1664 | A card without a command accepted Go | tests/service/test_service_permission.py |
| T1680 | The drawer hid a permission block's command | web/src/components/sections.test.ts |
| T1681 | Copy and Go on a permission card did not copy the command or post to /go | web/src/components/drawer-actions.test.ts |
| T1665 | The command runner lost output or the exit code | tests/service/test_service_permission.py |
| T1666 | A Go command that hangs was never killed | tests/service/test_service_permission.py |
