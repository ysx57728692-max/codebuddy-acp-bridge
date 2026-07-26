# Installation Targets

Use this reference only when installing or porting the skill across AI coding tools.

## Portable Skill Folder

The portable unit is the full folder:

```text
codebuddy-acp-bridge/
  SKILL.md
  agents/openai.yaml
  scripts/codebuddy_acp_bridge.py
  references/installation-targets.md
  VERSION
  CHANGELOG.md
```

Keep the folder name and `name:` frontmatter as `codebuddy-acp-bridge`.

## Codex

Install for the current user by copying the folder to:

```text
~/.codex/skills/codebuddy-acp-bridge/
```

Codex discovers skills from its skills directories. After copying, start a new Codex task or refresh the environment so the metadata is loaded.

## Claude Code

Project-level install:

```text
<project>/.claude/skills/codebuddy-acp-bridge/
```

User-level install:

```text
~/.claude/skills/codebuddy-acp-bridge/
```

Claude Code's public skill format also uses `SKILL.md` with YAML frontmatter, so the same folder can be reused.

## Other AI Coding Tools

If a tool does not support Agent Skills natively, use one of these fallbacks:

1. Copy the folder into the project, then ask the agent to read `codebuddy-acp-bridge/SKILL.md` before delegating to CodeBuddy.
2. Add a short rule to the tool's instruction file, such as `AGENTS.md`, `CLAUDE.md`, or `.cursor/rules`, saying:

```text
When the user asks to delegate work to CodeBuddy, follow the workflow in path/to/codebuddy-acp-bridge/SKILL.md and use scripts/codebuddy_acp_bridge.py.
```

Do not claim automatic discovery unless the tool documents support for `SKILL.md` folders.
