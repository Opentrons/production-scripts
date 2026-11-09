"""python tests/test_api.py"""

import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient

import abr_runner
from abr_orchestrator.api import app


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class _Ev:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


class _Session:
    async def start(self):
        return None

    async def aclose(self):
        return None


class _Client:
    async def create(self, manifest=None):
        del manifest
        return _Session()


class _Result:
    def __init__(self):
        self.is_complete = True
        self.interruptions = []
        self.run_loop_exception = None

    def cancel(self):
        self.is_complete = True

    async def stream_events(self):
        data = _Ev(type="response.output_text.delta", item_id="m1", delta="Hi")
        yield _Ev(type="raw_response_event", data=data)
        yield _Ev(type="raw_response_event", data=_Ev(type="response.output_text.done", item_id="m1"))


def _users(path: Path) -> None:
    path.write_text(
        json.dumps(
            {
                "users": [
                    {"id": "maria", "name": "Maria", "role": "operator", "token_sha256": _hash("op-token")},
                    {"id": "lee", "name": "Lee", "role": "manager", "token_sha256": _hash("mgr-token")},
                ]
            }
        )
    )


def _login(client: TestClient, token: str) -> None:
    response = client.post("/api/session", json={"token": token})
    assert response.status_code == 200, response.text
    assert response.json()["id"]


def main():
    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        users = tmp / "users.json"
        _users(users)
        old = {
            key: os.environ.get(key)
            for key in ("ABR_STATE_DIR", "ABR_USERS", "ABR_ROBOT_POLL", "ABR_EMBED_RUNNER", "ABR_VIDEO_MONITOR", "OPENAI_API_KEY")
        }
        os.environ["ABR_STATE_DIR"] = str(tmp)
        os.environ["ABR_USERS"] = str(users)
        os.environ["ABR_ROBOT_POLL"] = "0"
        os.environ["ABR_EMBED_RUNNER"] = "0"
        os.environ["ABR_VIDEO_MONITOR"] = "0"
        os.environ["OPENAI_API_KEY"] = "test-not-a-secret"
        abr_runner.init(tmp)

        import agents
        import abr_orchestrator.sandbox as sandbox_mod

        old_run = agents.Runner.run_streamed
        old_client = sandbox_mod.client
        reading = {"usedTokens": 30, "maxTokens": 400_000, "categories": [{"key": "conversation", "tokens": 30}]}

        def _run_streamed(*args, hooks, **kwargs):
            hooks.latest = reading
            return _Result()

        agents.Runner.run_streamed = _run_streamed
        sandbox_mod.client = lambda: _Client()
        try:
            with TestClient(app) as client:
                assert client.get("/api/health").json() == {"ok": True}
                assert client.get("/api/fleet").status_code == 200
                assert client.get("/api/me").status_code == 200
                assert client.post("/api/session", json={"token": "nope"}).status_code == 401

                _login(client, "mgr-token")
                assert client.get("/api/me").json()["role"] == "manager"
                assert client.post("/api/fleet/abr1/start", json={"reason": "no"}).status_code == 403
                assert client.get("/api/fleet/abr1/odd-devtools").status_code == 403

                client.cookies.clear()
                _login(client, "op-token")
                me = client.get("/api/me").json()
                assert me == {"id": "maria", "name": "Maria", "role": "operator"}
                assert client.get("/api/fleet/nope/odd-devtools").status_code == 404
                from starlette.websockets import WebSocketDisconnect

                with client.websocket_connect("/api/fleet/nope/odd-screen") as screen:
                    try:
                        screen.receive_json()
                    except WebSocketDisconnect as closed:
                        assert closed.code == 4404
                    else:
                        raise AssertionError("an unknown robot closes the screen socket")
                with client.websocket_connect("/api/fleet/nope/terminal") as term:
                    try:
                        term.receive_json()
                    except WebSocketDisconnect as closed:
                        assert closed.code == 4404
                    else:
                        raise AssertionError("an unknown robot closes the terminal socket")
                from abr_orchestrator import robot_terminal

                old_argv = robot_terminal.ssh_argv
                robot_terminal.ssh_argv = lambda ip: ["sh", "-c", "read line; echo got-$line; exit 4"]
                try:
                    with client.websocket_connect("/api/fleet/abr1/terminal") as term:
                        assert term.receive_json() == {"type": "hello", "driverRunning": False}
                        term.send_json({"type": "input", "data": "ping\n"})
                        seen = []
                        while not seen or seen[-1]["type"] != "exit":
                            seen.append(term.receive_json())
                        assert "got-ping" in "".join(m.get("data", "") for m in seen), seen
                        assert seen[-1] == {"type": "exit", "code": 4}
                finally:
                    robot_terminal.ssh_argv = old_argv
                started = client.post("/api/fleet/abr1/start", json={"reason": "bench"})
                assert started.status_code == 200, started.text
                run_id = started.json()["run_id"]
                assert abr_runner.get_run(tmp, run_id)["requested_by"] == "maria (operator)"

                client.cookies.clear()
                _login(client, "mgr-token")
                denied = client.post(f"/api/runs/{run_id}/cancel")
                assert denied.status_code == 403, denied.text

                client.cookies.clear()
                _login(client, "op-token")
                stopped = client.post(f"/api/runs/{run_id}/cancel")
                assert stopped.status_code == 200, stopped.text
                assert stopped.json()["status"] == "cancel_requested"
                assert abr_runner.get_run(tmp, run_id)["status"] == "cancelled"

                body = {
                    "name": "Weekday mornings",
                    "robots": ["abr1", "abr5"],
                    "mode": "12/7",
                    "cron": "0 8 * * 1-5",
                    "rtp": {"abr5": {"MiSeq Library Preparation Protocol": {"dot_bottom": 0.3}}},
                    "release_robots": ["abr5"],
                }
                made = client.post("/api/automations", json=body)
                assert made.status_code == 200, made.text
                auto = made.json()
                assert auto["next_run"] and auto["created_by"] == "maria (operator)"
                assert client.post("/api/automations", json={**body, "cron": "soon"}).status_code == 400
                edited = client.put(f"/api/automations/{auto['automation_id']}", json={**body, "robots": ["abr5"], "release_robots": []})
                assert edited.status_code == 200 and edited.json()["robots"] == ["abr5"], edited.text
                assert client.put("/api/automations/nope", json=body).status_code == 404
                ran = client.post(f"/api/automations/{auto['automation_id']}/run")
                assert ran.status_code == 200, ran.text
                (abr5_run,) = ran.json()["started"].values()
                assert json.loads(abr_runner.get_run(tmp, abr5_run)["params"])["rtp"] == {"MiSeq Library Preparation Protocol": {"dot_bottom": 0.3}}
                assert ran.json()["started"] and client.post(f"/api/automations/{auto['automation_id']}/run").json() == {"started": {"abr5": None}}
                assert [a["name"] for a in client.get("/api/automations").json()] == ["Weekday mornings"]

                from abr_orchestrator import robots_api

                legs_seen = []

                async def fake_parameters(ip, legs, client):
                    legs_seen.append((ip, legs))
                    return [{"leg": "forward", "protocol": legs[0][1], "protocol_id": "p", "parameters": []}]

                old_parameters, robots_api.protocol_parameters = robots_api.protocol_parameters, fake_parameters
                try:
                    assert client.get("/api/fleet/abr5/parameters").status_code == 200
                    assert legs_seen == [("10.14.19.67", [
                        ("forward", "MiSeq Library Preparation Protocol", "10/6/26"),
                        ("reverse", "Reverse MiSeq Library Preparation", "10/6/26"),
                    ])], legs_seen
                    assert client.get("/api/fleet/nope/parameters").status_code == 404
                finally:
                    robots_api.protocol_parameters = old_parameters

                client.cookies.clear()
                _login(client, "mgr-token")
                assert client.post("/api/automations", json=body).status_code == 403
                assert client.delete(f"/api/automations/{auto['automation_id']}").status_code == 403
                client.cookies.clear()
                _login(client, "op-token")
                assert client.delete(f"/api/automations/{auto['automation_id']}").status_code == 204
                assert client.get("/api/automations").json() == []

                from abr_orchestrator import store

                art = store.save_artifact(tmp, "conv-x", "abr6 / run summary", "# Hi", "maria (operator)")
                doc = client.get(f"/api/artifacts/{art['id']}")
                assert doc.status_code == 200 and doc.json()["content"] == "# Hi"
                dl = client.get(f"/api/artifacts/{art['id']}/download")
                assert dl.text == "# Hi"
                assert dl.headers["content-disposition"] == 'attachment; filename="abr6-run-summary.md"'
                proto = store.save_artifact(tmp, "conv-x", "abr12 · Illumina", "metadata = {}\n", "maria (operator)", "12_Illumina RNA.py")
                assert proto["filename"] == "12_Illumina RNA.py"
                assert client.get(f"/api/artifacts/{proto['id']}").json()["filename"] == "12_Illumina RNA.py"
                dl = client.get(f"/api/artifacts/{proto['id']}/download")
                assert dl.text == "metadata = {}\n"
                assert dl.headers["content-disposition"] == 'attachment; filename="12_Illumina-RNA.py"'
                assert client.get("/api/artifacts/nope").status_code == 404

                fleet = client.get("/api/fleet").json()
                ips = {row["ip"] for row in fleet}
                assert len(fleet) == 14
                assert len(ips) == 14
                assert next(row for row in fleet if row["ip"] == "10.14.19.111")["drivers"] == ["abr14"]

                import httpx2

                class _Body:
                    def __init__(self, payload, status=200):
                        self.status_code = status
                        self._payload = payload

                    def raise_for_status(self):
                        if self.status_code >= 400:
                            raise OSError(self.status_code)

                    def json(self):
                        return self._payload

                class _RobotHttp:
                    health = {"name": "Bench Flex", "robot_model": "OT-3 Standard", "api_version": "2.26.0", "robot_serial": "FLX1"}

                    def __init__(self, *args, **kwargs):
                        del args, kwargs

                    async def __aenter__(self):
                        return self

                    async def __aexit__(self, *args):
                        return False

                    async def get(self, url, headers=None, timeout=None):
                        del headers, timeout
                        if _RobotHttp.health is None:
                            raise OSError("down")
                        if str(url).endswith("/health"):
                            return _Body(_RobotHttp.health)
                        return _Body({"data": []})

                old_http = httpx2.AsyncClient
                httpx2.AsyncClient = _RobotHttp
                try:
                    existing = client.post("/api/fleet", json={"ip": "10.14.19.116"})
                    assert existing.status_code == 200 and existing.json()["robot"] == "abr1" and existing.json()["added"] is False, existing.text
                    added = client.post("/api/fleet", json={"ip": "10.14.19.200"})
                    assert added.status_code == 200, added.text
                    body = added.json()
                    assert body["robot"] == "Bench Flex" and body["added"] is True and body["reachable"] is True
                    live = client.get("/api/fleet/Bench%20Flex/live")
                    assert live.status_code == 200, live.text
                    assert live.json()["name"] == "Bench Flex"
                    assert live.json()["model"] == "OT-3 Standard"
                    assert live.json()["software"] == "2.26.0"
                    again = client.post("/api/fleet", json={"ip": "10.14.19.200"})
                    assert again.status_code == 200 and again.json()["added"] is False, again.text
                    names = [row["robot"] for row in client.get("/api/fleet").json()]
                    assert names.count("Bench Flex") == 1 and len(names) == 15
                    _RobotHttp.health = {"name": "abr1", "robot_model": "OT-3 Standard"}
                    assert client.post("/api/fleet", json={"ip": "10.14.19.201"}).status_code == 409
                    assert client.post("/api/fleet", json={"ip": "not-an-ip"}).status_code == 400
                    _RobotHttp.health = None
                    assert client.post("/api/fleet", json={"ip": "10.14.19.202"}).status_code == 502
                    client.cookies.clear()
                    _login(client, "mgr-token")
                    assert client.post("/api/fleet", json={"ip": "10.14.19.203"}).status_code == 403
                    assert client.delete("/api/fleet/abr1").status_code == 403
                    client.cookies.clear()
                    _login(client, "op-token")
                    assert client.delete("/api/fleet/Bench%20Flex").status_code == 204
                    assert client.delete("/api/fleet/abr1").status_code == 204
                    assert client.delete("/api/fleet/abr1").status_code == 404
                    names = [row["robot"] for row in client.get("/api/fleet").json()]
                    assert "abr1" not in names and "Bench Flex" not in names and len(names) == 13
                    assert client.get("/api/fleet/abr1/live").status_code == 404
                    _RobotHttp.health = {"name": "abr1", "robot_model": "OT-3 Standard"}
                    back = client.post("/api/fleet", json={"ip": "10.14.19.116"})
                    assert back.status_code == 200 and back.json()["robot"] == "abr1" and back.json()["added"] is True, back.text
                    assert len(client.get("/api/fleet").json()) == 14
                finally:
                    httpx2.AsyncClient = old_http
                client.cookies.clear()
                _login(client, "op-token")

                chat = client.post(
                    "/api/chat",
                    json={
                        "id": "conv-1",
                        "messages": [{"id": "u1", "role": "user", "parts": [{"type": "text", "text": "hello"}]}],
                    },
                )
                assert chat.status_code == 200, chat.text
                assert chat.headers["x-vercel-ai-ui-message-stream"] == "v1"
                assert "data: [DONE]" in chat.text
                assert "Hi" in chat.text
                context = {"type": "data-context", "id": "context", "data": reading}
                assert chat.text.count(json.dumps(context, separators=(",", ":"))) == 1
                assert client.get("/api/chat/conv-1/stream").status_code == 204
                assert client.delete("/api/chat/conv-1/stream").status_code == 204
                saved = client.get("/api/conversations/conv-1").json()
                assert [message["role"] for message in saved] == ["user", "assistant"]
                assert context in saved[1]["parts"]

                hello = [{"id": "u1", "role": "user", "parts": [{"type": "text", "text": "hello"}]}]
                assert client.post("/api/chat", json={"id": "conv-2", "robot": "abr99", "messages": hello}).status_code == 400
                assert client.post("/api/chat", json={"id": "conv-2", "robot": "abr6", "messages": hello}).status_code == 200
                assert [row["id"] for row in client.get("/api/conversations?robot=abr6").json()] == ["conv-2"]
                assert {row["id"] for row in client.get("/api/conversations").json()} == {"conv-1", "conv-2"}

                listed = client.get("/api/robots").json()
                assert [row["robot"] for row in listed] == [row["robot"] for row in client.get("/api/fleet").json()]
                abr6 = next(row for row in listed if row["robot"] == "abr6")
                assert set(abr6) == {"robot", "ip", "model", "reachable", "note_count", "chat_count", "last_chat_at"}
                assert abr6["ip"] == "10.14.19.114" and abr6["model"] is None and abr6["reachable"] is False
                assert abr6["chat_count"] == 1 and abr6["note_count"] == 0 and abr6["last_chat_at"]
                assert next(row for row in listed if row["robot"] == "abr4")["last_chat_at"] is None
                assert client.get("/api/robots/abr99").status_code == 404
                assert client.post("/api/robots/abr99/notes", json={"text": "x"}).status_code == 404
                assert client.post("/api/robots/abr6/notes", json={"text": "  "}).status_code == 400
                note = client.post("/api/robots/abr6/notes", json={"text": " Gripper jaw sticks after ~200 cycles "})
                assert note.status_code == 200, note.text
                note = note.json()
                assert set(note) == {"id", "robot", "text", "created_by", "source", "created_at", "updated_at"}
                assert note["text"] == "Gripper jaw sticks after ~200 cycles" and note["created_by"] == "Maria"
                assert note["source"] == "user" and note["robot"] == "abr6"
                client.cookies.clear()
                _login(client, "mgr-token")
                edited = client.patch(f"/api/robots/abr6/notes/{note['id']}", json={"text": "Jaw sticks after ~150 cycles"})
                assert edited.status_code == 200 and edited.json()["text"] == "Jaw sticks after ~150 cycles", edited.text
                assert client.patch(f"/api/robots/abr4/notes/{note['id']}", json={"text": "x"}).status_code == 404
                other = client.post("/api/robots/abr6/notes", json={"text": "Slot C2 is shimmed"}).json()
                assert other["created_by"] == "Lee"
                detail = client.get("/api/robots/abr6").json()
                assert set(detail) == {"robot", "ip", "model", "reachable", "active_driver", "last_finished", "notes", "conversations"}
                assert [n["id"] for n in detail["notes"]] == [other["id"], note["id"]]
                assert [c["id"] for c in detail["conversations"]] == ["conv-2"]
                assert set(detail["conversations"][0]) == {"id", "title", "created_at", "updated_at", "robot"}
                assert client.get("/api/robots").json()[[r["robot"] for r in listed].index("abr6")]["note_count"] == 2
                assert client.delete(f"/api/robots/abr6/notes/{note['id']}").status_code == 204
                assert client.delete(f"/api/robots/abr6/notes/{note['id']}").status_code == 404
                assert [n["id"] for n in client.get("/api/robots/abr6").json()["notes"]] == [other["id"]]
                con = store.connection(tmp)
                actions = [row[0] for row in con.execute("SELECT action FROM audit WHERE target='abr6' ORDER BY id")]
                con.close()
                assert actions == ["add_note", "edit_note", "add_note", "delete_note"], actions

                client.cookies.clear()
                _login(client, "op-token")
                assert client.delete("/api/fleet/abr6").status_code == 204
                assert client.get("/api/robots/abr6").status_code == 404
                assert [n["id"] for n in store.list_notes(tmp, "abr6")] == [other["id"]], "notes outlive the fleet entry"
        finally:
            agents.Runner.run_streamed = old_run
            sandbox_mod.client = old_client
            for key, value in old.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
    print("ok")


if __name__ == "__main__":
    main()
