<!-- vendored from fleet v7.4.0 (plugins/fleet/skills/pr-watch/references/child-session.md) by `fleet sync`; edit it in fleet, not here: `fleet drift` fails on any change -->
# Creating the watcher session

The tools are the claude-code-remote server's, in a Claude cloud session. None of this has been run end to end: if a call is refused or a tool's description says otherwise, follow the tool and tell your user what differed.

1. Find your own session id: `get_session` with no arguments describes the calling session.
2. Call `create_session`, once per pull request:

   | Parameter | Value | Why |
   | --- | --- | --- |
   | `source_url` | the repository's GitHub URL (`list_repos` gives it) | the child gets its own checkout, with the vendored skills |
   | `source_revision` | the pull request's branch | it starts from the pull request's code |
   | `outcome_branch` | the same branch | its pushes land on the pull request, not on a branch of its own |
   | `model` | the repository's default in its `CLAUDE.md` model routing | watching means fixing checks and findings, which is the default's work |
   | `effort` | the level that routing names, if it names one; else leave it out | |
   | `title` | `Watch PR #<number>: <its title>` | your user finds it in the session list |
   | `permission_mode` | leave it out | never `plan`, which waits for an approval nobody gives |
   | `prompt` | below | |

   The prompt, with the placeholders filled in:

   ```text
   You watch pull request #<number> in <owner>/<repo>, branch <branch>, until it merges or closes. Read AGENTS.md, then load the fleet-pr-watch skill and follow its Watcher section, which holds every rule. Your parent session is <your session id>: message it only as that section says, with send_message.
   ```

3. Keep the child's session id from the result: you send it your user's answers with `send_message`.

Nothing else goes in the prompt: the skill and the repository's own files carry the rules, so a correction to the watch is a change to this skill, not to each prompt.
