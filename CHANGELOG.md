# Changelog

## 0.2.0 - 2026-07-26

- Fixed a CodeBuddy Bash/tool execution deadlock by no longer declaring `terminal` or `fs` client capabilities that the bridge does not implement.
- Kept tool execution on the CodeBuddy server side unless a future bridge implements server-to-client JSON-RPC request handling.
- Added `--event-log` to capture raw `session/update` events as JSON Lines for post-run diagnostics.
- Added `--max-wall-seconds` to return collected text when a prompt exceeds the caller's wall-clock budget.
- Updated public docs with the planner/executor/reviewer workflow, login handling, and validation guidance.

## 0.1.0 - 2026-07-26

- Initial public skill release.
