# CodeBuddy ACP Bridge

[English README](./README.md)

当前版本：`0.2.0`

CodeBuddy ACP Bridge 是一个可移植的 Agent Skill，用来让 Codex、Claude Code 或其他 AI 编程工具先规划任务，再通过本地 CodeBuddy Code 的 ACP 接口委派有边界的执行任务，最后收集结果并验收。

它适合这样的工作流：

```text
强模型规划 -> 本地 CodeBuddy 执行 -> 强模型验收
```

## 为什么有用

- 让一个 AI 工具负责规划和审查，让 CodeBuddy 负责执行。
- 把交给 CodeBuddy 的任务限制在明确范围内，附带验收标准。
- 在真正委派前检查常见本地环境问题。
- 引导用户完成本地 CodeBuddy 扫码/授权登录。
- 默认只连接本地 ACP 服务，降低误传敏感信息的风险。

## 仓库内容

```text
SKILL.md                              Agent Skill 指令
scripts/codebuddy_acp_bridge.py       只依赖 Python 标准库的 ACP 客户端
references/installation-targets.md    Codex、Claude Code 和其他工具的安装路径说明
agents/openai.yaml                    可选的 Codex/OpenAI UI 元数据
VERSION                               当前公开版本
CHANGELOG.md                          版本变更记录
```

## 环境要求

- macOS、Linux 或 Windows，Python 3.9+
- 已安装 CodeBuddy Code CLI，并且可以运行 `codebuddy`
- 已启动本地 CodeBuddy HTTP 服务

启动 CodeBuddy：

```bash
codebuddy --serve --port 8080 --session-id my-session
```

如果需要登录，打开本地页面：

```text
http://127.0.0.1:8080/
```

按页面提示扫码或授权登录。看到登录成功后，回到 AI 工具或终端继续。

## 快速开始

先运行本地环境检查：

```bash
PYTHONPYCACHEPREFIX=/tmp/codebuddy-acp-pycache \
python3 scripts/codebuddy_acp_bridge.py \
  --doctor \
  --cwd /path/to/project
```

发送一个有边界的任务：

```bash
PYTHONPYCACHEPREFIX=/tmp/codebuddy-acp-pycache \
python3 scripts/codebuddy_acp_bridge.py \
  --cwd /path/to/project \
  --json \
  --event-log /tmp/codebuddy-acp-events.jsonl \
  --max-wall-seconds 120 \
  "Only reply: PONG from CodeBuddy."
```

如果希望首次登录流程更顺滑：

```bash
PYTHONPYCACHEPREFIX=/tmp/codebuddy-acp-pycache \
python3 scripts/codebuddy_acp_bridge.py \
  --doctor \
  --open-login \
  --wait-login \
  --cwd /path/to/project
```

## 作为 Skill 安装

### Codex

复制整个目录到：

```text
~/.codex/skills/codebuddy-acp-bridge/
```

### Claude Code

可以安装到项目级或用户级目录：

```text
<project>/.claude/skills/codebuddy-acp-bridge/
~/.claude/skills/codebuddy-acp-bridge/
```

### 其他 AI 编程工具

如果工具不能自动识别 Agent Skills，可以把本仓库复制到项目里，并在该工具的规则文件中加入：

```text
当用户要求把任务交给 CodeBuddy 执行时，读取 codebuddy-acp-bridge/SKILL.md，并使用 scripts/codebuddy_acp_bridge.py。
```

## 示例规划提示词

你可以对规划模型说：

```text
使用 CodeBuddy ACP Bridge。先规划任务，再把有边界的执行部分交给 CodeBuddy，最后验收结果。

任务：检查这个项目结构，并总结主要入口。
```

AI 应该：

1. 先运行 `--doctor`。
2. 如果 CodeBuddy 未启动或未登录，提示用户处理。
3. 只把有边界的执行任务发给 CodeBuddy。
4. 读取 CodeBuddy 返回后再判断结果是否合格。

## 工具执行边界

`0.2.0` 版本会刻意保持 ACP `clientCapabilities` 为空。这个 bridge 没有实现 server-to-client JSON-RPC 请求处理，也就是说它不能替 CodeBuddy 响应终端或文件工具请求。如果声明 `terminal` 或 `fs`，CodeBuddy 可能把 Bash/文件执行委托给 bridge，导致任务卡在 `tool_executing`。

除非后续完整实现并测试 server-to-client RPC 响应，否则应该让工具执行保留在 CodeBuddy server 侧。

需要验证工具执行时，建议使用：

```bash
PYTHONPYCACHEPREFIX=/tmp/codebuddy-acp-pycache \
python3 scripts/codebuddy_acp_bridge.py \
  --cwd /path/to/project \
  --json \
  --event-log /tmp/codebuddy-acp-events.jsonl \
  --max-wall-seconds 120 \
  "运行有边界的验证任务，并报告结果。"
```

## 安全说明

- 除非用户明确批准其他端点，否则 `--base-url` 应指向可信的本地 CodeBuddy 服务。
- 不要把密钥、token、支付信息或无关隐私数据发给 CodeBuddy。
- 首次检查或风险任务优先使用 `--mode plan`。
- 脚本默认拦截 `bypassPermissions` 和 `fullAccess`，除非显式传入 `--allow-risky-mode`。
- `--doctor` 输出会刻意保持简洁，不打印本机绝对路径或进程 ID。

## 常见问题

如果 `--doctor` 报告 `server` 失败：

```bash
codebuddy --serve --port 8080 --session-id my-session
```

如果 `--doctor` 报告 `auth` 失败：

```text
打开 http://127.0.0.1:8080/ 并完成扫码/授权登录。
```

如果模型选择失败，去掉 `--model` 重试，或选择 CodeBuddy UI 中可见的模型。

如果 Bash 或文件工具看起来卡住，请先确认正在使用 `0.2.0` 或更新版本，并且没有重新在 ACP `clientCapabilities` 里加入 `terminal` 或 `fs`。

## 许可证

MIT License。见 [LICENSE](./LICENSE)。
