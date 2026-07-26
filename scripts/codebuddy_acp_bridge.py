#!/usr/bin/env python3
"""Small ACP client for sending AI-agent-planned tasks to CodeBuddy Code.

The local CodeBuddy server must already be running, for example:

    codebuddy --serve --port 8080 --session-id my-session
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
import urllib.error
import urllib.request
import uuid
import webbrowser
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterable, Iterator, List, Optional


JSONDict = Dict[str, Any]


class CodeBuddyError(RuntimeError):
    """Raised when CodeBuddy returns an API or protocol error."""


class CodeBuddyPromptTimeout(CodeBuddyError):
    """Raised when the prompt stream exceeds the caller's wall-clock limit."""

    def __init__(self, message: str, response: str) -> None:
        super().__init__(message)
        self.response = response


def iter_sse_json(lines: Iterable[Any]) -> Iterator[JSONDict]:
    """Yield JSON objects from an SSE/NDJSON-ish stream.

    CodeBuddy ACP sends lines such as:

        :ok
        event: message
        data: {"jsonrpc":"2.0", ...}

    Only JSON-bearing `data:` lines are yielded.
    """

    for raw_line in lines:
        if isinstance(raw_line, bytes):
            line = raw_line.decode("utf-8", errors="replace")
        else:
            line = raw_line
        line = line.strip()
        if not line or line.startswith(":") or line.startswith("event:"):
            continue
        if line.startswith("data:"):
            line = line[5:].strip()
        if not line:
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            yield value


def extract_agent_text(message: JSONDict) -> str:
    """Return visible assistant text from one ACP notification, if present."""

    if message.get("method") != "session/update":
        return ""

    params = message.get("params")
    if not isinstance(params, dict):
        return ""

    update = params.get("update")
    if not isinstance(update, dict):
        return ""
    if update.get("sessionUpdate") != "agent_message_chunk":
        return ""

    content = update.get("content")
    if not isinstance(content, dict):
        return ""
    if content.get("type") != "text":
        return ""

    text = content.get("text")
    return text if isinstance(text, str) else ""


@dataclass
class ACPClient:
    base_url: str = "http://127.0.0.1:8080"
    timeout: Optional[float] = 120.0
    connection_id: Optional[str] = None

    def health(self) -> JSONDict:
        return self._get_json("/api/v1/health", require_codebuddy_header=True)

    def auth_status(self) -> JSONDict:
        return self._get_json("/api/v1/auth/status", require_codebuddy_header=False)

    def preflight(
        self,
        wait_login: bool = False,
        wait_login_seconds: int = 180,
        open_login: bool = False,
    ) -> None:
        """Check server reachability and login state before starting ACP."""

        try:
            self.health()
        except CodeBuddyError as exc:
            raise CodeBuddyError(
                "CodeBuddy HTTP 服务不可达。请先在另一个终端运行：\n"
                "  codebuddy --serve --port 8080 --session-id my-session\n"
                f"然后重试。本次错误：{exc}"
            ) from exc

        if open_login:
            webbrowser.open(self.base_url.rstrip("/") + "/")

        deadline = time.monotonic() + wait_login_seconds
        while True:
            status = self.auth_status()
            authenticated = status.get("authenticated")
            if authenticated is not False:
                return
            if not wait_login or time.monotonic() >= deadline:
                break
            print(
                "CodeBuddy 尚未登录。请打开 http://127.0.0.1:8080/ 扫码/授权登录，"
                "脚本正在等待...",
                file=sys.stderr,
            )
            time.sleep(5)

        if authenticated is False:
            raise CodeBuddyError(
                "CodeBuddy 尚未登录。请打开 http://127.0.0.1:8080/ ，"
                "按页面提示扫码/授权登录；看到“登录成功，返回 CLI 继续使用”后，"
                "再重新运行本任务。"
            )

    def connect(self) -> str:
        response = self._post_json("/api/v1/acp/connect", {})
        connection_id = response.get("connectionId")
        if not isinstance(connection_id, str) or not connection_id:
            raise CodeBuddyError(f"ACP connect did not return connectionId: {response}")
        self.connection_id = connection_id
        return connection_id

    def initialize(self) -> JSONDict:
        return self.rpc(
            "initialize",
            {
                "protocolVersion": 1,
                "clientInfo": {"name": "codebuddy-acp-bridge", "version": "0.2.0"},
                "clientCapabilities": {
                    # Do NOT declare terminal/fs capabilities here.
                    # This bridge does not implement server->client RPC request
                    # handling (its rpc() SSE loop only processes session/update
                    # notifications and matching RPC responses). If these are
                    # True, the serve delegates Bash/file tool execution to the
                    # client; the bridge silently skips those requests (id !=
                    # request_id -> continue), causing an indefinite tool_executing
                    # deadlock with no shell subprocess spawned. Leaving this
                    # empty forces the serve to execute all tools server-side.
                },
            },
        )

    def new_session(self, cwd: str, mcp_servers: Optional[List[Any]] = None) -> str:
        result = self.rpc(
            "session/new",
            {
                "cwd": cwd,
                "mcpServers": [] if mcp_servers is None else mcp_servers,
            },
        )
        session_id = result.get("sessionId")
        if not isinstance(session_id, str) or not session_id:
            raise CodeBuddyError(f"session/new did not return sessionId: {result}")
        return session_id

    def load_session(self, session_id: str) -> JSONDict:
        return self.rpc("session/load", {"sessionId": session_id})

    def set_model(self, session_id: str, model_id: str) -> None:
        self.rpc("session/set_model", {"sessionId": session_id, "modelId": model_id})

    def set_mode(self, session_id: str, mode_id: str) -> None:
        self.rpc("session/set_mode", {"sessionId": session_id, "modeId": mode_id})

    def prompt(
        self,
        session_id: str,
        text: str,
        on_update: Optional[Callable[[JSONDict], None]] = None,
        max_wall_seconds: Optional[float] = None,
    ) -> str:
        chunks: List[str] = []
        started_at = time.monotonic()

        def collect(message: JSONDict) -> None:
            chunk = extract_agent_text(message)
            if chunk:
                chunks.append(chunk)
            if on_update is not None:
                on_update(message)
            if max_wall_seconds is not None and time.monotonic() - started_at > max_wall_seconds:
                raise CodeBuddyPromptTimeout(
                    f"Prompt exceeded --max-wall-seconds={max_wall_seconds}",
                    "".join(chunks),
                )

        self.rpc(
            "session/prompt",
            {"sessionId": session_id, "prompt": [{"type": "text", "text": text}]},
            on_update=collect,
        )
        return "".join(chunks)

    def rpc(
        self,
        method: str,
        params: JSONDict,
        on_update: Optional[Callable[[JSONDict], None]] = None,
    ) -> JSONDict:
        if not self.connection_id:
            raise CodeBuddyError("ACP connection is not established")

        request_id = str(uuid.uuid4())
        payload = {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}

        for message in self._post_sse("/api/v1/acp", payload):
            if message.get("method") == "session/update":
                if on_update is not None:
                    on_update(message)
                continue

            if message.get("id") != request_id:
                continue

            if "error" in message:
                raise CodeBuddyError(json.dumps(message["error"], ensure_ascii=False))

            result = message.get("result")
            if isinstance(result, dict):
                return result
            if result is None:
                return {}
            raise CodeBuddyError(f"Unexpected RPC result for {method}: {result!r}")

        raise CodeBuddyError(f"ACP stream ended before RPC response for {method}")

    def _post_json(self, path: str, payload: JSONDict) -> JSONDict:
        body = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            self._url(path),
            data=body,
            method="POST",
            headers=self._headers(content_type="application/json"),
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise CodeBuddyError(self._format_http_error(exc)) from exc
        except urllib.error.URLError as exc:
            raise CodeBuddyError(f"Cannot reach CodeBuddy at {self.base_url}: {exc}") from exc

        if not isinstance(data, dict):
            raise CodeBuddyError(f"Unexpected JSON response: {data!r}")
        return data

    def _get_json(self, path: str, require_codebuddy_header: bool) -> JSONDict:
        request = urllib.request.Request(
            self._url(path),
            method="GET",
            headers=self._headers() if require_codebuddy_header else {},
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise CodeBuddyError(self._format_http_error(exc)) from exc
        except urllib.error.URLError as exc:
            raise CodeBuddyError(f"Cannot reach CodeBuddy at {self.base_url}: {exc}") from exc

        if not isinstance(data, dict):
            raise CodeBuddyError(f"Unexpected JSON response: {data!r}")
        return data

    def _post_sse(self, path: str, payload: JSONDict) -> Iterator[JSONDict]:
        body = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            self._url(path),
            data=body,
            method="POST",
            headers=self._headers(
                content_type="application/json",
                accept="application/json, text/event-stream",
            ),
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                yield from iter_sse_json(response)
        except urllib.error.HTTPError as exc:
            raise CodeBuddyError(self._format_http_error(exc)) from exc
        except urllib.error.URLError as exc:
            raise CodeBuddyError(f"Cannot reach CodeBuddy at {self.base_url}: {exc}") from exc

    def _headers(self, content_type: Optional[str] = None, accept: Optional[str] = None) -> Dict[str, str]:
        headers = {"X-CodeBuddy-Request": "1"}
        if content_type:
            headers["Content-Type"] = content_type
        if accept:
            headers["Accept"] = accept
        if self.connection_id:
            headers["acp-connection-id"] = self.connection_id
        return headers

    def _url(self, path: str) -> str:
        return self.base_url.rstrip("/") + path

    @staticmethod
    def _format_http_error(exc: urllib.error.HTTPError) -> str:
        body = exc.read().decode("utf-8", errors="replace")
        return f"HTTP {exc.code} {exc.reason}: {body}"


def parse_args(argv: List[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Send a task to a local CodeBuddy Code ACP server and print the agent response."
    )
    parser.add_argument("prompt", nargs="*", help="Task text to send. Reads stdin when omitted.")
    parser.add_argument(
        "--doctor",
        action="store_true",
        help="Run local environment checks and exit without sending a prompt.",
    )
    parser.add_argument(
        "--base-url",
        default=os.environ.get("CODEBUDDY_URL", "http://127.0.0.1:8080"),
        help="CodeBuddy HTTP server URL. Default: %(default)s",
    )
    parser.add_argument(
        "--cwd",
        default=os.getcwd(),
        help="Working directory for a new CodeBuddy session. Default: current directory.",
    )
    parser.add_argument("--session-id", help="Existing ACP session id to load instead of creating one.")
    parser.add_argument("--model", help="Optional CodeBuddy model id, such as deepseek-v4-flash.")
    parser.add_argument("--mode", help="Optional permission mode, such as plan, default, or acceptEdits.")
    parser.add_argument(
        "--allow-risky-mode",
        action="store_true",
        help="Allow risky modes such as bypassPermissions or fullAccess.",
    )
    parser.add_argument(
        "--wait-login",
        action="store_true",
        help="Wait for CodeBuddy login instead of failing immediately when unauthenticated.",
    )
    parser.add_argument(
        "--wait-login-seconds",
        type=int,
        default=180,
        help="How long to wait for login when --wait-login is set. Default: %(default)s",
    )
    parser.add_argument(
        "--open-login",
        action="store_true",
        help="Open the CodeBuddy login page in the default browser during preflight.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=120.0,
        help="Socket timeout in seconds. Use 0 for no timeout. Default: %(default)s",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print a JSON object containing connectionId, sessionId, and response.",
    )
    parser.add_argument(
        "--show-events",
        action="store_true",
        help="Also print non-text ACP event updates to stderr for debugging.",
    )
    parser.add_argument(
        "--event-log",
        help="Write raw ACP session/update events as JSON lines for debugging and post-run validation.",
    )
    parser.add_argument(
        "--max-wall-seconds",
        type=float,
        help="Stop waiting for the prompt after this many wall-clock seconds and return any collected text.",
    )
    return parser.parse_args(argv)


def prompt_from_args(args: argparse.Namespace) -> str:
    if args.prompt:
        return " ".join(args.prompt)
    if not sys.stdin.isatty():
        return sys.stdin.read().strip()
    raise CodeBuddyError("Missing prompt. Pass text as arguments or pipe it on stdin.")


def validate_args(args: argparse.Namespace, prompt: Optional[str]) -> None:
    cwd = os.path.abspath(args.cwd)
    if not os.path.isdir(cwd):
        raise CodeBuddyError(f"--cwd does not exist or is not a directory: {cwd}")
    if prompt is not None and not prompt.strip():
        raise CodeBuddyError("Prompt is empty after trimming whitespace.")
    risky_modes = {"bypassPermissions", "fullAccess"}
    if args.mode in risky_modes and not args.allow_risky_mode:
        raise CodeBuddyError(
            f"--mode {args.mode} is risky. Rerun with --allow-risky-mode only if the user explicitly approved it."
        )


def run_doctor(client: ACPClient, args: argparse.Namespace) -> int:
    checks: List[JSONDict] = []

    def add(name: str, ok: bool, detail: str) -> None:
        checks.append({"name": name, "ok": ok, "detail": detail})

    add("python", True, sys.version.split()[0])
    codebuddy_path = shutil.which("codebuddy")
    add(
        "codebuddy-cli",
        codebuddy_path is not None,
        "found in PATH" if codebuddy_path else "not found; install CodeBuddy CLI and ensure it is in PATH",
    )
    cwd = os.path.abspath(args.cwd)
    add("cwd", os.path.isdir(cwd), "exists" if os.path.isdir(cwd) else "not found; check --cwd")

    try:
        client.health()
        add("server", True, "reachable")
    except CodeBuddyError as exc:
        add(
            "server",
            False,
            "start CodeBuddy first: codebuddy --serve --port 8080 --session-id my-session; "
            + str(exc),
        )

    try:
        if args.open_login:
            webbrowser.open(client.base_url.rstrip("/") + "/")
        deadline = time.monotonic() + args.wait_login_seconds
        while True:
            status = client.auth_status()
            authenticated = status.get("authenticated")
            if authenticated is not False or not args.wait_login or time.monotonic() >= deadline:
                break
            print(
                "CodeBuddy 尚未登录。请打开 http://127.0.0.1:8080/ 扫码/授权登录，"
                "doctor 正在等待...",
                file=sys.stderr,
            )
            time.sleep(5)
        add(
            "auth",
            authenticated is not False,
            "authenticated" if authenticated is not False else "open http://127.0.0.1:8080/ and scan/login",
        )
    except CodeBuddyError as exc:
        add("auth", False, str(exc))

    ok = all(bool(check["ok"]) for check in checks)
    if args.json:
        print(json.dumps({"ok": ok, "checks": checks}, ensure_ascii=False, indent=2))
    else:
        for check in checks:
            mark = "OK" if check["ok"] else "FAIL"
            print(f"[{mark}] {check['name']}: {check['detail']}")
        if not ok:
            print("\n下一步：先修复 FAIL 项；如果是 auth 失败，请打开 http://127.0.0.1:8080/ 扫码登录。")
    return 0 if ok else 1


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    timeout = None if args.timeout == 0 else args.timeout
    client = ACPClient(
        base_url=args.base_url,
        timeout=timeout,
    )
    event_log_handle = None

    def write_event(record: JSONDict) -> None:
        if event_log_handle is None:
            return
        event_log_handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        event_log_handle.flush()

    try:
        if args.doctor:
            return run_doctor(client, args)

        prompt = prompt_from_args(args)
        validate_args(args, prompt)
        if args.event_log:
            event_log_path = os.path.abspath(args.event_log)
            event_log_dir = os.path.dirname(event_log_path)
            if event_log_dir:
                os.makedirs(event_log_dir, exist_ok=True)
            event_log_handle = open(event_log_path, "a", encoding="utf-8")
            write_event({"type": "bridge_start", "time": time.time(), "cwd": os.path.abspath(args.cwd)})
        client.preflight(
            wait_login=args.wait_login,
            wait_login_seconds=args.wait_login_seconds,
            open_login=args.open_login,
        )
        connection_id = client.connect()
        client.initialize()

        if args.session_id:
            session_id = args.session_id
            client.load_session(session_id)
        else:
            session_id = client.new_session(os.path.abspath(args.cwd))

        if args.model:
            client.set_model(session_id, args.model)
        if args.mode:
            client.set_mode(session_id, args.mode)

        write_event(
            {
                "type": "bridge_session",
                "time": time.time(),
                "connectionId": connection_id,
                "sessionId": session_id,
                "model": args.model,
                "mode": args.mode,
            }
        )

        def log_event(message: JSONDict) -> None:
            write_event({"type": "session_update", "time": time.time(), "message": message})
            if not args.show_events:
                return
            params = message.get("params")
            update = params.get("update") if isinstance(params, dict) else None
            if isinstance(update, dict):
                kind = update.get("sessionUpdate")
                if kind != "agent_message_chunk":
                    print(f"[event] {kind}", file=sys.stderr)

        timed_out = False
        try:
            response = client.prompt(
                session_id,
                prompt,
                on_update=log_event,
                max_wall_seconds=args.max_wall_seconds,
            )
        except CodeBuddyPromptTimeout as exc:
            timed_out = True
            response = exc.response
            write_event({"type": "bridge_timeout", "time": time.time(), "message": str(exc)})

        if args.json:
            print(
                json.dumps(
                    {
                        "connectionId": connection_id,
                        "sessionId": session_id,
                        "response": response,
                        "timedOut": timed_out,
                        "eventLog": os.path.abspath(args.event_log) if args.event_log else None,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
        else:
            print(response)
            if timed_out:
                print("[codebuddy_acp_bridge] prompt timed out; inspect --event-log for captured events.", file=sys.stderr)
        return 0
    except CodeBuddyError as exc:
        print(f"codebuddy_acp_bridge: {exc}", file=sys.stderr)
        return 1
    finally:
        if event_log_handle is not None:
            event_log_handle.close()


if __name__ == "__main__":
    raise SystemExit(main())
