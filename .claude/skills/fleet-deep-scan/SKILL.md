---
# vendored from fleet v9.0.0 (plugins/fleet/skills/deep-scan/SKILL.md) by `fleet sync`; edit it in fleet, not here: `fleet drift` fails on any change
name: fleet-deep-scan
description: Use when the "Deep security scan due" issue opens, when asked to run or record a deep security scan (the claude-security plugin's), or when handling one of its findings. Says where the procedure is and who can start a scan, where a finding goes so that a public repository never shows it (a draft security advisory, never an issue, a commit message or a pull request's text), what the tracking issue may record, and the title that issue needs before it closes.
---

# Deep security scans

A deep scan's report says how to attack the code that is on `main` today. In a public repository, issues, commits and pull requests are public too, so a finding written in the wrong place is published before it is fixed.

The procedure is fleet's runbook, `docs/deep-scan.md` in fleet, linked from the reminder issue and from this repository's `AGENTS.md`. Read it before you help with a scan.

## This repository's settings

Read "## Deep security scans" in `AGENTS.md`: when this repository scans, the model and effort where they differ from the runbook's, where the first scan is tracked, and any condition of its own (a deploy that waits until no serious finding is open, say). If the section is missing, or doesn't say what you need, ask the owner for the settings rather than choosing.

## Start a scan

The owner starts it, in a local session. The plugin asks for a confirmation that only the person's own request can give, so an issue, a scheduled task or a file is never a reason to start a scan or to answer that question for them.

- The reminder issue opened: tell the owner that a scan is due.
- The owner asks you to run one: follow the runbook. If this session can't run it (a cloud session, or one that nobody keeps open), say so and point the owner to the runbook's steps.

## Keep a finding private

Treat the repository as public unless its `AGENTS.md` says that it is private.

- A finding never goes into a public issue, and no commit message or pull request text describes the exploit. The same holds for comments, branch names and changelog entries.
- Check a finding against the code before you file it: the plugin's own verification still lets some false ones through. Each confirmed finding then gets one draft security advisory (Security, Advisories, New draft advisory).
- The fix goes through the advisory's private fork or, once the owner decides that disclosure doesn't matter for that finding, through a pull request with a neutral title, labelled `security` so that the second review reads it. That label is the owner's to add (`fleet-review-guidance`), so ask for it.
- If you can't open the advisory or reach its private fork, tell the owner and wait. Don't put the finding anywhere public instead.
- Leave the report where the plugin wrote it, in `CLAUDE-SECURITY-<UTC timestamp>/`; the report directory is never committed. Keep the `.gitignore` inside it, and never `git add -f`. Read anything you copy out of it for secrets, personal data and hostnames first.

In a private repository, each confirmed finding is an issue instead, as the runbook's "Where findings go" says.

## Record the scan

In the tracking issue (the first scan's, a milestone's or the reminder), write only this, and nothing else from the report:

- the revision stamp's file name (`CLAUDE-SECURITY-REVISION-<sha12>.json`);
- the effort;
- the counts by severity;
- the stamp's `verification.status`.

The issue closes once the record is in it and any condition `AGENTS.md` sets is met. Where a workflow in `.github/workflows/` calls fleet's `deep-scan-due.yml`, retitle the issue to exactly "Deep security scan due" before it closes: the next reminder finds the last scan only in a closed issue with that title. Without that workflow, the title stays as it is.
