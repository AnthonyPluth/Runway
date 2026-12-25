<!-- vendored from fleet v9.0.0 (templates/github/pull_request_template.md) by `fleet sync`; edit it in fleet, not here: `fleet drift` fails on any change -->
## What

<!-- What changed and why, in a few lines. One paragraph per line: don't hard-wrap, GitHub wraps it to the screen. -->

## Testing

<!-- What you ran and what passed (the tests your change touches; CI runs the full suite), and what you did not or could not run. Per-behaviour verification goes in the Verification table below. -->

## Verification

<!-- One row per dimension of the change: each behaviour a user sees, each failure path, a migration, a permission, anything AGENTS.md calls an invariant. Status is `verified` or `not verified`. How: the command, flow, test or manual step you ran (for `not verified`: why it couldn't be, and what would make it verifiable). Evidence: a test name, a flow name, a screenshot path or a command's output summary; never a step you didn't run in this session. Every gap is a `not verified` row, never left out. Keep the two marker lines; `fleet checks` and the reviews read the table between them. -->
<!-- fleet-verification -->
| Dimension | Status | How | Evidence |
| --- | --- | --- | --- |
<!-- /fleet-verification -->
