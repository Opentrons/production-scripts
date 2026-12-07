"""Local orchestrator interface. No user directory and no role file.

ABR_ROLE selects the tool set (default operator). Bind address is localhost.
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import json
import os
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import abr_runner
from abr_runner.runner import _repo, _state

_pending: dict[str, tuple] = {}
runner_fn = None  # tests inject this; production calls the model


def _role() -> str:
    return os.environ.get("ABR_ROLE", "operator")


def _live(payload, user_id: str, role: str):
    from agents import Runner
    from agents.run import RunConfig
    from agents.sandbox import SandboxRunConfig

    from abr_orchestrator.agent import orchestrator, with_snapshot
    from abr_orchestrator.context import OrchestratorContext
    from abr_orchestrator.model import configure_model, load_config
    from abr_orchestrator.sandbox import client, stop_session

    cfg = load_config()
    configure_model(cfg)
    state, repo = _state(), _repo()
    abr_runner.init(state)
    for path in (
        state / "scratch",
        state / "runs",
        repo / "sandbox" / "logs",
        repo / "sandbox" / "summaries",
        repo / "sandbox" / "workspaces",
        repo / "sandbox" / "bin",
    ):
        path.mkdir(parents=True, exist_ok=True)
    agent = orchestrator(user_id, role)

    async def _go():
        session = await client().create(manifest=agent.default_manifest)
        await session.start()
        try:
            return await Runner.run(
                agent,
                with_snapshot(payload, user_id, role),
                context=OrchestratorContext(user_id, role, f"cli:{user_id}"),
                max_turns=cfg.max_turns,
                run_config=RunConfig(sandbox=SandboxRunConfig(session=session)),
            )
        finally:
            await stop_session(session)

    return asyncio.run(_go())


def _finish(result) -> str:
    if getattr(result, "interruptions", None):
        approval_id = uuid.uuid4().hex[:8]
        _pending[approval_id] = result
        names = ", ".join(getattr(item, "tool_name", None) or "tool" for item in result.interruptions)
        return f"approval {approval_id} needed for {names}"
    return str(getattr(result, "final_output", result))


def ask(question: str, *, user_id: str | None = None, role: str | None = None, confirm: bool = False) -> str:
    user_id = user_id or getpass.getuser()
    role = role or _role()
    result = runner_fn(question) if runner_fn else _live(question, user_id, role)
    text = _finish(result)
    if text.startswith("approval ") and confirm:
        approval_id = text.split()[1]
        answer = input(f"{text}. allow? [y/n] ")
        return decide(approval_id, answer.strip().lower() in {"y", "yes"}, user_id=user_id, role=role)
    return text


def decide(approval_id: str, allow: bool, *, user_id: str | None = None, role: str | None = None) -> str:
    try:
        result = _pending.pop(approval_id)
    except KeyError:
        raise KeyError(approval_id) from None
    state = result.to_state()
    for item in result.interruptions:
        (state.approve if allow else state.reject)(item)
    user_id = user_id or getpass.getuser()
    role = role or _role()
    resumed = runner_fn(state) if runner_fn else _live(state, user_id, role)
    return _finish(resumed)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return

    def _json(self, code: int, body) -> None:
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _read(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if not length:
            return {}
        return json.loads(self.rfile.read(length))

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/health":
            self._json(200, {"ok": True})
            return
        abr_runner.init(_state())
        if parsed.path == "/runs":
            status = parse_qs(parsed.query).get("status", [None])[0]
            self._json(200, abr_runner.query_runs(_state(), status=status))
            return
        if parsed.path.startswith("/runs/"):
            run_id = parsed.path.removeprefix("/runs/")
            try:
                self._json(200, abr_runner.get_run(_state(), run_id))
            except ValueError:
                self._json(404, {"error": "not found"})
            return
        self._json(404, {"error": "not found"})

    def do_POST(self):
        parsed = urlparse(self.path)
        body = self._read()
        if parsed.path == "/chat":
            text = ask(body.get("question", ""))
            raw = ("data: " + json.dumps({"text": text}) + "\n\n").encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        if parsed.path.startswith("/approvals/"):
            approval_id = parsed.path.removeprefix("/approvals/")
            try:
                text = decide(approval_id, bool(body.get("allow")))
            except KeyError:
                self._json(404, {"error": "not found"})
                return
            self._json(200, {"text": text})
            return
        self._json(404, {"error": "not found"})


def serve(host: str | None = None, port: int = 8765) -> None:
    import uvicorn

    uvicorn.run(
        "abr_orchestrator.api:app",
        host=host or os.environ.get("ABR_WEB_HOST", "127.0.0.1"),
        port=port,
        workers=1,
    )


def chat() -> None:
    print("abr chat. Type exit to stop.")
    while True:
        try:
            line = input("> ")
        except EOFError:
            return
        if line.strip() in {"exit", "quit"}:
            return
        if line.strip():
            print(ask(line, confirm=True))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="abr")
    sub = parser.add_subparsers(dest="cmd", required=True)
    ask_p = sub.add_parser("ask")
    ask_p.add_argument("question")
    sub.add_parser("chat")
    serve_p = sub.add_parser("serve")
    serve_p.add_argument("--port", type=int, default=int(os.environ.get("ABR_PORT", "8765")))
    ok_p = sub.add_parser("approve")
    ok_p.add_argument("approval_id")
    no_p = sub.add_parser("deny")
    no_p.add_argument("approval_id")
    reset_p = sub.add_parser("reset-password")
    reset_p.add_argument("username")
    args = parser.parse_args(argv)
    if args.cmd == "reset-password":
        from abr_orchestrator import auth, store

        password = getpass.getpass(f"new password for {args.username}: ")
        if password != getpass.getpass("again: "):
            raise SystemExit("passwords differ")
        try:
            store.set_password(_state(), args.username, password)
        except (auth.AuthError, store.StoreError) as exc:
            raise SystemExit(str(exc)) from None
        print(f"password changed; {args.username} is logged out everywhere")
        return
    if args.cmd == "ask":
        print(ask(args.question, confirm=True))
    elif args.cmd == "chat":
        chat()
    elif args.cmd == "serve":
        serve(port=args.port)
    elif args.cmd == "approve":
        print(decide(args.approval_id, True))
    else:
        print(decide(args.approval_id, False))


if __name__ == "__main__":
    main()
