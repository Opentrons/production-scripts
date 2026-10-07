"""python tests/test_cli.py"""

import json
import os
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import abr_runner
from abr_orchestrator import cli


class _Result:
    def __init__(self, text="", interruptions=None):
        self.final_output = text
        self.interruptions = interruptions or []
        self.allowed = None

    def to_state(self):
        return self

    def approve(self, item):
        del item
        self.allowed = True

    def reject(self, item):
        del item
        self.allowed = False


def _get(url):
    try:
        with urllib.request.urlopen(url) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def _post(url, body, event=False):
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request) as response:
        raw = response.read().decode()
        if event:
            assert raw.startswith("data: ")
            return response.status, json.loads(raw.removeprefix("data: ").strip())
        return response.status, json.loads(raw)


def main():
    with tempfile.TemporaryDirectory() as raw:
        os.environ["ABR_STATE_DIR"] = raw
        abr_runner.init(Path(raw))
        calls = []

        def fake(payload):
            calls.append(payload)
            if payload == "file it":
                return _Result(interruptions=[type("Item", (), {"tool_name": "file_ticket"})()])
            if isinstance(payload, _Result):
                assert payload.allowed is True
                return _Result("filed")
            return _Result("two runs")

        cli.runner_fn = fake
        cli._pending.clear()
        try:
            assert cli.ask("status") == "two runs"
            pending = cli.ask("file it")
            approval_id = pending.split()[1]
            assert pending == f"approval {approval_id} needed for file_ticket"
            assert cli.decide(approval_id, True) == "filed"
            try:
                cli.decide(approval_id, True)
            except KeyError:
                pass
            else:
                raise AssertionError("approval reused")

            run_id = abr_runner.enqueue(Path(raw), "abr1", requested_by="test")
            server = ThreadingHTTPServer(("127.0.0.1", 0), cli.Handler)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f"http://127.0.0.1:{server.server_address[1]}"
            try:
                assert _get(base + "/health")[1] == {"ok": True}
                listed = _get(base + "/runs?status=queued")[1]["runs"]
                assert listed[0]["run_id"] == run_id
                assert _get(base + f"/runs/{run_id}")[1]["script_id"] == "abr1"
                assert _get(base + "/runs/missing")[0] == 404
                assert _post(base + "/chat", {"question": "status"}, event=True)[1] == {"text": "two runs"}
            finally:
                server.shutdown()
                thread.join(2)
        finally:
            cli.runner_fn = None
            cli._pending.clear()

        os.environ["ABR_STATE_DIR"] = raw
        os.environ["OPENAI_API_KEY"] = "test-not-a-secret"
        seen = {}

        class _Session:
            async def start(self):
                seen["started"] = True

        class _Client:
            async def create(self, manifest=None):
                seen["root"] = manifest.root
                return _Session()

        async def _fake_run(*args, **kwargs):
            seen["session"] = kwargs["run_config"].sandbox.session
            return _Result("hi")

        import agents
        import abr_orchestrator.model as model
        import abr_orchestrator.sandbox as sandbox_mod

        old = (sandbox_mod.client, agents.Runner.run, model.configure_model)
        sandbox_mod.client = lambda: _Client()
        agents.Runner.run = _fake_run
        model.configure_model = lambda cfg: cfg.model_id
        try:
            assert cli._live("hello", "me", "operator").final_output == "hi"
            assert seen["started"] is True
            assert seen["root"] == (Path(raw) / "scratch").resolve().as_posix()
            assert isinstance(seen["session"], _Session)
        finally:
            sandbox_mod.client, agents.Runner.run, model.configure_model = old
            os.environ.pop("OPENAI_API_KEY", None)
    print("ok")


if __name__ == "__main__":
    main()
