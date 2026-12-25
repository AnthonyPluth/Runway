---
# vendored from fleet v9.0.0 (templates/github/ISSUE_TEMPLATE/agent-task.md) by `fleet sync`; edit it in fleet, not here: `fleet drift` fails on any change
name: Agent task
about: One piece of work for one agent session (AGENTS.md, "Starting work")
title: ""
labels: []
---

<!-- One issue, one session, one pull request. Write each paragraph or list item as one line. Nothing personal and nothing from a real instance of the app, here or in the work: describe a case in general terms with made-up values. -->

**Context**

<!-- Why the work is needed and what exists today, with the real file names, commands and statuses. -->

**Scope**

<!-- What to build, as a list. Name the decisions a user would notice (wording, what's shown, defaults), so the agent doesn't have to choose them, and the files or areas it touches. -->

**Out of scope**

<!-- What's left out on purpose, and the neighbouring work another issue does (name that issue). -->

**Acceptance criteria**

<!-- How the result is checked, each one something the pull request can show: a test that fails before the change, `make verify` screenshots of named pages for anything on screen, a lint or Semgrep rule with its examples. The full suite is CI's to run, not the agent's before it pushes. -->

- [ ] CI passes on the pull request

**Tests**

<!-- The test files to add or extend; the lint rule, fleet check or test that will hold the change from now on ("a correction becomes a check"; "none" is a fine answer); and which of AGENTS.md's promises it touches, where the app has them. -->

**Depends on**

<!-- Issues that must merge first, or "nothing". A change that adds a migration or touches the same files as another open pull request lands after it. -->

**Model**

<!-- Opus or Sonnet, per CLAUDE.md's routing, and why if it isn't obvious. -->
