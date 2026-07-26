# CodeBuddy ACP Bridge

[中文说明](./README.zh-CN.md)

Current version: `0.2.0`

CodeBuddy ACP Bridge is a portable Agent Skill that lets Codex, Claude Code, or another AI coding agent plan a task, delegate bounded execution to a local CodeBuddy Code session through ACP, then collect and validate the result.

It is designed for the workflow:

```text
strong planner model -> local CodeBuddy executor -> planner validation
```

## Why It Is Useful

- Use one AI agent as the planner/reviewer and CodeBuddy as the executor.
- Keep CodeBuddy prompts scoped with explicit acceptance criteria.
- Detect common setup problems before delegation starts.
- Guide users through the local CodeBuddy scan/login step.
- Avoid leaking local secrets by defaulting to a local-only ACP server.

## Repository Contents

```text
SKILL.md                              Agent Skill instructions
scripts/codebuddy_acp_bridge.py       Standard-library ACP client
references/installation-targets.md    Install paths for Codex, Claude Code, and other tools
agents/openai.yaml                    Optional Codex/OpenAI UI metadata
VERSION                               Current public version
CHANGELOG.md                          Release notes
```

## Requirements

- macOS, Linux, or Windows with Python 3.9+
- CodeBuddy Code CLI installed and available as `codebuddy`
- A running local CodeBuddy HTTP server

Start CodeBuddy:

```bash
codebuddy --serve --port 8080 --session-id my-session
```

Then open the local page if login is required:

```text
http://127.0.0.1:8080/
```

Scan or authorize login in the browser. After CodeBuddy shows login success, return to your AI agent or terminal.

## Quick Start

Run the local environment check first:

```bash
PYTHONPYCACHEPREFIX=/tmp/codebuddy-acp-pycache \
python3 scripts/codebuddy_acp_bridge.py \
  --doctor \
  --cwd /path/to/project
```

Send a bounded task:

```bash
PYTHONPYCACHEPREFIX=/tmp/codebuddy-acp-pycache \
python3 scripts/codebuddy_acp_bridge.py \
  --cwd /path/to/project \
  --json \
  --event-log /tmp/codebuddy-acp-events.jsonl \
  --max-wall-seconds 120 \
  "Only reply: PONG from CodeBuddy."
```

For a smoother first login flow:

```bash
PYTHONPYCACHEPREFIX=/tmp/codebuddy-acp-pycache \
python3 scripts/codebuddy_acp_bridge.py \
  --doctor \
  --open-login \
  --wait-login \
  --cwd /path/to/project
```

## Install As A Skill

### Codex

Copy this folder to:

```text
~/.codex/skills/codebuddy-acp-bridge/
```

### Claude Code

Use either a project-level or user-level install:

```text
<project>/.claude/skills/codebuddy-acp-bridge/
~/.claude/skills/codebuddy-acp-bridge/
```

### Other AI Coding Tools

If the tool does not discover Agent Skills automatically, copy this repository into your project and add a short instruction to the tool's rule file:

```text
When the user asks to delegate work to CodeBuddy, follow codebuddy-acp-bridge/SKILL.md and use scripts/codebuddy_acp_bridge.py.
```

## Example Planner Prompt

Ask your planning agent:

```text
Use CodeBuddy ACP Bridge. First plan the task, then delegate the bounded executor work to CodeBuddy, then validate the result.

Task: inspect this project structure and summarize the main entry points.
```

The agent should:

1. Run `--doctor`.
2. Ask the user to start or log in to CodeBuddy if needed.
3. Send only the bounded executor task to CodeBuddy.
4. Review CodeBuddy's returned result before answering.

## Tool Execution Boundary

Version `0.2.0` intentionally leaves ACP `clientCapabilities` empty. The bridge does not implement server-to-client JSON-RPC request handling for terminal or file tools, so declaring `terminal` or `fs` would make CodeBuddy delegate Bash/file execution to the bridge and can leave the run stuck in `tool_executing`.

Keep tool execution on the CodeBuddy server side unless you also implement and test server-to-client RPC responses in the bridge.

For tool-heavy validation runs, prefer:

```bash
PYTHONPYCACHEPREFIX=/tmp/codebuddy-acp-pycache \
python3 scripts/codebuddy_acp_bridge.py \
  --cwd /path/to/project \
  --json \
  --event-log /tmp/codebuddy-acp-events.jsonl \
  --max-wall-seconds 120 \
  "Run the bounded validation task and report the result."
```

## Safety Notes

- Keep `--base-url` pointed at a trusted local CodeBuddy server unless the user explicitly approves another endpoint.
- Do not send secrets, tokens, payment details, or unrelated private data to CodeBuddy.
- Prefer `--mode plan` for first passes and risky work.
- The script blocks `bypassPermissions` and `fullAccess` unless `--allow-risky-mode` is explicitly provided.
- The `--doctor` output is intentionally terse and avoids printing local absolute paths or process IDs.

## Troubleshooting

If `--doctor` reports `server` failure:

```bash
codebuddy --serve --port 8080 --session-id my-session
```

If `--doctor` reports `auth` failure:

```text
Open http://127.0.0.1:8080/ and complete scan/login.
```

If model selection fails, rerun without `--model` or choose a model that is visible in your CodeBuddy UI.

If a Bash or file tool appears stuck, make sure you are running version `0.2.0` or newer and do not reintroduce `terminal` or `fs` entries under ACP `clientCapabilities`.

## License

MIT License. See [LICENSE](./LICENSE).
