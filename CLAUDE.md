# Claude Code notes

Repo conventions, commands and layout are in [AGENTS.md](AGENTS.md), imported below.

@AGENTS.md

## Model routing

<!-- fleet:begin model-routing v9.0.0 -->
Opus is the default. An issue names its model (the "Agent task" template); when delegating to a subagent, set its `model` accordingly:

- **Opus**, at `xhigh` effort (the Agent tool's `effort: xhigh`): the default, for everything not listed below, security work included.
- **Sonnet**: only for mechanical edits: renames, typo fixes, moving text without changing it.

Don't spawn a subagent for a task that takes a couple of tool calls to do inline.
<!-- fleet:end model-routing -->
