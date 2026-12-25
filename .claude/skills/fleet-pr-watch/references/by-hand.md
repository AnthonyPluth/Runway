<!-- vendored from fleet v9.0.0 (plugins/fleet/skills/pr-watch/references/by-hand.md) by `fleet sync`; edit it in fleet, not here: `fleet drift` fails on any change -->
# Watching without fleet's commands

`tools/fleet ci-why`, `pr-answer` and `prepush` arrive with a fleet release; a repository pinned to an older fleet answers that each is an invalid choice, and a repository without the shim has no `tools/fleet` at all. Do the same by hand, keeping to as few calls as you can:

| Command | By hand |
| --- | --- |
| `tools/fleet ci-why <number>` | the pull request's head commit, its check runs (`gh api repos/{owner}/{repo}/commits/{sha}/check-runs`), and the log of each failed one, read for its first error |
| `tools/fleet prepush` | what AGENTS.md asks before a push: the tests the change touches and the repository's linters, not the full suite, which CI runs |
| `tools/fleet pr-answer <number>` | resolve each bot thread you fixed or answered (`fleet-review-guidance`), then comment `@codex review` where the repository uses that reviewer |
| `tools/fleet quiet -- <command>` | the command itself, with its output cut to the failures (`tail`, or the test runner's quiet flag) |

Use `gh api` (REST): `gh`'s other commands may be refused where GitHub's GraphQL API is.

If `send_message` is refused in the watcher, make the message your final reply, so it shows in your session, and stop.
