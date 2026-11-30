"""ASGI app for the lab UI. One process, one worker, localhost by default.

Chat streams through the Agents SDK. Fleet, runs, and agents keep working
when the model is not configured.
"""

from __future__ import annotations

import json
import os
import contextlib
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse

import abr_runner
from abr_orchestrator.auth import COOKIE, AuthError, User
from abr_orchestrator.store import StoreError
from abr_orchestrator.model import configure_model, load_config, load_web_config
from abr_runner.runner import _load_env, _repo, _state

_START_ROLES = ("developer", "operator", "admin")
_CANCEL_ROLES = ("operator", "admin")


def _user_label(user: User) -> str:
    return f"{user.id} ({user.role})"


def _static_dir() -> Path:
    configured = Path(load_web_config().static_dir)
    if not configured.is_absolute():
        configured = _repo() / configured
    return configured


async def current_user(request: Request) -> User:
    user = _session_user(request.cookies.get(COOKIE))
    if user is None:
        raise HTTPException(401, "not logged in")
    return user


def _session_user(token: str | None) -> User | None:
    from abr_orchestrator import store

    return store.user_for_session(_state(), token) if token else None


def _require(user: User, roles: tuple[str, ...]) -> None:
    if user.role not in roles:
        raise HTTPException(403, user.role)


@asynccontextmanager
async def _lifespan(app: FastAPI):
    from abr_orchestrator import agents_catalog, robots_api, store
    from abr_orchestrator.agent import orchestrator

    _load_env()
    state = _state()
    abr_runner.init(state)
    store.open_store(state)
    store.expire_unrestorable(state)
    for path in (state / "scratch", state / "runs", _repo() / "sandbox" / "logs"):
        path.mkdir(parents=True, exist_ok=True)
    app.state.model_error = None
    try:
        app.state.config = load_config()
        configure_model(app.state.config)
    except Exception as exc:
        app.state.config = None
        app.state.model_error = str(exc).splitlines()[0][:200]
    app.state.runs = {}
    cache = robots_api.RobotCache(state)
    app.state.robots = cache
    if os.environ.get("ABR_ROBOT_POLL", "1") != "0":
        await cache.start()
    # ponytail: the fleet button only enqueues. This thread is what runs main.py.
    # ABR_EMBED_RUNNER=0 when abr-runner.service is up — shutdown here kills drivers.
    runner_stop = None
    runner = None
    if os.environ.get("ABR_EMBED_RUNNER", "1") != "0":
        import threading

        runner_stop = threading.Event()
        runner = threading.Thread(
            target=abr_runner.serve,
            args=(state, runner_stop),
            name="abr-runner",
            daemon=True,
        )
        runner.start()
    # Touch the builder once so a missing import fails at startup, not mid-chat.
    del orchestrator, agents_catalog
    # Same IPs as the fleet page. ABR_VIDEO_MONITOR=0 leaves the cameras alone.
    monitor_stop = None
    monitor = None
    try:
        if os.environ.get("ABR_VIDEO_MONITOR", "1") != "0":
            import threading

            from monitor.service import serve as monitor_serve

            monitor_stop = threading.Event()
            monitor = threading.Thread(
                target=monitor_serve,
                args=(state, monitor_stop),
                name="video-monitor",
                daemon=True,
            )
            monitor.start()
        yield
    finally:
        if monitor is not None:
            monitor_stop.set()
            monitor.join(timeout=20)
        if runner_stop is not None:
            runner_stop.set()
            runner.join(timeout=20)
        for run in list(app.state.runs.values()):
            cancel = getattr(run, "cancel", None)
            if cancel:
                cancel()
        await cache.stop()


app = FastAPI(lifespan=_lifespan)


@app.exception_handler(StoreError)
async def _store_error(_request: Request, exc: StoreError):
    return JSONResponse({"detail": str(exc)}, status_code=exc.status)


@app.get("/api/health")
def health():
    return {"ok": True}


@app.exception_handler(AuthError)
async def _auth_error(_request: Request, exc: AuthError):
    return JSONResponse({"detail": str(exc)}, status_code=exc.status)


def _me(user: User) -> dict:
    return {"id": user.id, "name": user.name, "role": user.role, "prefs": user.prefs}


def _logged_in(request: Request, user: User) -> JSONResponse:
    from abr_orchestrator import store

    response = JSONResponse(_me(user))
    response.set_cookie(
        COOKIE,
        store.create_session_token(_state(), user),
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https",
        max_age=8 * 3600,
        path="/",
    )
    return response


def _credentials(body) -> tuple[str, str]:
    if not isinstance(body, dict):
        raise HTTPException(400, "expected a JSON object")
    username, password = body.get("username"), body.get("password")
    if not isinstance(username, str) or not isinstance(password, str):
        raise HTTPException(400, "username and password are required")
    return username.strip(), password


@app.post("/api/users")
async def register(request: Request):
    from abr_orchestrator import store

    body = await request.json()
    username, password = _credentials(body)
    name = body.get("name") if isinstance(body.get("name"), str) else ""
    return _logged_in(request, store.create_user(_state(), username, password, name))


@app.post("/api/session")
async def login(request: Request):
    from abr_orchestrator import auth, store

    username, password = _credentials(await request.json())
    key = f"{username.lower()}@{request.client.host if request.client else ''}"
    auth.check_lock(key)
    user = store.user_for_login(_state(), username, password)
    if user is None:
        auth.record_failure(key)
        raise HTTPException(401, "wrong username or password")
    auth.clear_failures(key)
    return _logged_in(request, user)


@app.delete("/api/session")
async def logout(request: Request):
    from abr_orchestrator import store

    token = request.cookies.get(COOKIE)
    if token:
        store.drop_session(_state(), token)
    response = Response(status_code=204)
    response.delete_cookie(COOKIE, path="/")
    return response


@app.get("/api/me")
def me(user: User = Depends(current_user)):
    return _me(user)


@app.patch("/api/me")
async def update_me(request: Request, user: User = Depends(current_user)):
    from abr_orchestrator import store

    body = await request.json()
    if not isinstance(body, dict) or not {"name", "prefs"} & set(body):
        raise HTTPException(400, "send name and/or prefs")
    # ponytail: not atomic; a bad prefs after a good name leaves the rename saved.
    if "name" in body:
        user.name = store.set_name(_state(), user.id, body["name"])
    if "prefs" in body:
        user.prefs = store.update_prefs(_state(), user.id, body["prefs"])
    return _me(user)


@app.post("/api/chat")
async def chat(request: Request, user: User = Depends(current_user)):
    from abr_orchestrator import store, stream

    body = await request.json()
    robot = body.get("robot") or None
    if robot is not None and _robot_ip(robot) is None:
        raise HTTPException(400, f"unknown robot {robot!r}")
    conv = store.ensure_conversation(_state(), body["id"], robot, owner=user.id)
    messages = body.get("messages") or []
    if not messages:
        raise HTTPException(400, "messages required")
    last = messages[-1]
    approval = stream.approval_response_in(last) or _approval_field(body)
    if approval is None and app.state.model_error:
        raise HTTPException(503, "model is not configured")
    title_from = None
    if approval:
        run_input = ("approval", approval)
    else:
        first = not conv.get("title")
        store.save_user_message(_state(), conv, last)
        run_input = stream.text_of(last)
        if first and run_input.strip():
            title_from = run_input
    return _follow(stream.start_turn(conv, user, run_input, title_from=title_from))


@app.get("/api/chat/{conv_id}/stream")
def rejoin_chat(conv_id: str, user: User = Depends(current_user)):
    from abr_orchestrator import store, stream

    store.get_conversation(_state(), conv_id, owner=user.id)
    turn = stream.live_turn(conv_id)
    return Response(status_code=204) if turn is None else _follow(turn)


@app.delete("/api/chat/{conv_id}/stream")
def stop_chat(conv_id: str, user: User = Depends(current_user)):
    from abr_orchestrator import store, stream

    store.get_conversation(_state(), conv_id, owner=user.id)
    stream.stop_turn(conv_id)
    return Response(status_code=204)


def _follow(turn) -> StreamingResponse:
    from abr_orchestrator import stream

    return StreamingResponse(
        stream.follow(turn),
        media_type="text/event-stream",
        headers={
            "x-vercel-ai-ui-message-stream": "v1",
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


def _approval_field(body: dict):
    raw = body.get("approval")
    if isinstance(raw, dict) and raw.get("approvalId") is not None and "approved" in raw:
        return {"approvalId": raw["approvalId"], "approved": bool(raw["approved"])}
    return None


@app.get("/api/conversations")
def conversations(robot: str | None = None, user: User = Depends(current_user)):
    from abr_orchestrator import store

    return store.list_conversations(_state(), robot or None, owner=user.id)


@app.get("/api/conversations/{conv_id}")
def conversation(conv_id: str, user: User = Depends(current_user)):
    from abr_orchestrator import store

    return store.messages_for(_state(), conv_id, owner=user.id)


@app.get("/api/conversations/{conv_id}/jobs")
def conversation_jobs(conv_id: str, user: User = Depends(current_user)):
    from abr_orchestrator import jobs, store

    store.get_conversation(_state(), conv_id, owner=user.id)
    return jobs.status(conv_id)


@app.patch("/api/conversations/{conv_id}")
async def rename(conv_id: str, request: Request, user: User = Depends(current_user)):
    from abr_orchestrator import store

    body = await request.json()
    store.rename_conversation(_state(), conv_id, body.get("title") or "", owner=user.id)
    return {"ok": True}


@app.delete("/api/conversations/{conv_id}")
def remove_conversation(conv_id: str, user: User = Depends(current_user)):
    from abr_orchestrator import store, stream

    store.delete_conversation(_state(), conv_id, owner=user.id)
    stream.stop_turn(conv_id)
    return Response(status_code=204)


def _robot_ip(robot: str) -> str | None:
    from abr_orchestrator import fleet as fleet_mod

    return fleet_mod.robot_ips(_state()).get(robot)


@app.get("/api/fleet")
def fleet(user: User = Depends(current_user)):
    del user
    from abr_orchestrator import fleet as fleet_mod

    protocol = app.state.robots.snapshot() if getattr(app.state, "robots", None) else {}
    return fleet_mod.snapshot(_state(), protocol)


@app.post("/api/fleet")
async def add_robot(request: Request, user: User = Depends(current_user)):
    import httpx2 as httpx

    from abr_orchestrator import fleet as fleet_mod
    from abr_orchestrator import store

    _require(user, _START_ROLES)
    body = await request.json()
    try:
        ip = fleet_mod.parse_ip(body.get("ip") if isinstance(body, dict) else "")
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    known = next((name for name, known_ip in fleet_mod.robot_ips(_state()).items() if known_ip == ip), None)
    if known:
        protocol = app.state.robots.snapshot() if getattr(app.state, "robots", None) else {}
        row = next(row for row in fleet_mod.snapshot(_state(), protocol) if row["robot"] == known)
        return {**row, "added": False}
    try:
        async with httpx.AsyncClient() as client:
            info = await fleet_mod.discover(ip, client)
            saved = fleet_mod.remember_robot(_state(), ip, info)
            if saved["added"] and getattr(app.state, "robots", None):
                await app.state.robots.poll_once([ip], client)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    except LookupError as exc:
        raise HTTPException(502, str(exc)) from None
    if saved["added"]:
        store.audit(_state(), user, "add_robot", saved["robot"], ip)
    protocol = app.state.robots.snapshot() if getattr(app.state, "robots", None) else {}
    row = next(row for row in fleet_mod.snapshot(_state(), protocol) if row["ip"] == ip)
    return {**row, "added": saved["added"]}


@app.delete("/api/fleet/{robot}")
def remove_robot(robot: str, user: User = Depends(current_user)):
    from abr_orchestrator import fleet as fleet_mod
    from abr_orchestrator import store

    _require(user, _START_ROLES)
    ip = _robot_ip(robot)
    if not fleet_mod.forget_robot(_state(), robot):
        raise HTTPException(404, "unknown robot")
    store.audit(_state(), user, "remove_robot", robot, ip)
    return Response(status_code=204)


@app.get("/api/fleet/{robot}/live")
async def robot_live(robot: str, user: User = Depends(current_user)):
    del user
    import httpx2 as httpx

    ip = _robot_ip(robot)
    if not ip:
        raise HTTPException(404, "unknown robot")
    async with httpx.AsyncClient() as client:
        return await app.state.robots.live(ip, client)


@app.get("/api/fleet/{robot}/odd-devtools")
async def robot_odd_devtools(robot: str, user: User = Depends(current_user)):
    import httpx2 as httpx

    from abr_orchestrator import robots_api, store

    _require(user, _START_ROLES)
    ip = _robot_ip_or_404(robot)
    try:
        async with httpx.AsyncClient() as client:
            found = await robots_api.odd_devtools(ip, client)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from None
    except Exception:
        raise HTTPException(502, f"the touchscreen did not answer on port {robots_api.ODD_CDP_PORT}") from None
    store.audit(_state(), user, "open_odd_devtools", robot, found["screen"])
    return found


@app.websocket("/api/fleet/{robot}/odd-screen")
async def robot_odd_screen(robot: str, ws: WebSocket):
    import httpx2 as httpx
    import websockets

    from abr_orchestrator import odd_screen, robots_api, store

    user = _session_user(ws.cookies.get(COOKIE))
    await ws.accept()
    if user is None:
        await ws.close(4401, "not logged in")
        return
    control = user.role in _START_ROLES
    ip = _robot_ip(robot)
    if not ip:
        await ws.close(4404, "unknown robot")
        return
    try:
        async with httpx.AsyncClient() as client:
            target = await robots_api.odd_devtools(ip, client)
        cdp = await websockets.connect(target["ws"], max_size=None, open_timeout=5)
    except Exception:
        await ws.send_json({"type": "error", "message": f"the touchscreen did not answer on port {robots_api.ODD_CDP_PORT}"})
        await ws.close(1011)
        return
    store.audit(_state(), user, "open_odd_screen", robot, "control" if control else "view")
    try:
        async with cdp:
            await ws.send_json({"type": "hello", "control": control, "route": target["screen"]})
            await odd_screen.relay(cdp, ws, control)
    except WebSocketDisconnect:
        pass
    finally:
        with contextlib.suppress(Exception):
            await ws.close()


@app.websocket("/api/fleet/{robot}/terminal")
async def robot_terminal_socket(robot: str, ws: WebSocket):
    from abr_orchestrator import fleet, robot_terminal, store

    user = _session_user(ws.cookies.get(COOKIE))
    await ws.accept()
    if user is None:
        await ws.close(4401, "not logged in")
        return
    ip = _robot_ip(robot)
    if not ip:
        await ws.close(4404, "unknown robot")
        return
    store.audit(_state(), user, "open_robot_terminal", robot, None)
    drivers = fleet._drivers_by_robot(_state()).get(robot, [])
    running = any(run["status"] == "running" for run in fleet._driver_runs(_state(), drivers))
    try:
        await ws.send_json({"type": "hello", "driverRunning": running})
        await robot_terminal.relay(robot_terminal.ssh_argv(ip), ws)
    except WebSocketDisconnect:
        pass
    finally:
        with contextlib.suppress(Exception):
            await ws.close()


def _robot_ip_or_404(robot: str) -> str:
    ip = _robot_ip(robot)
    if not ip:
        raise HTTPException(404, "unknown robot")
    return ip


def _robot_rows() -> list[dict]:
    from abr_orchestrator import fleet as fleet_mod

    protocol = app.state.robots.snapshot() if getattr(app.state, "robots", None) else {}
    added = fleet_mod.added_robots(_state())
    return [
        {**row, "model": (added.get(row["robot"]) or {}).get("model")}
        for row in fleet_mod.snapshot(_state(), protocol)
    ]


@app.get("/api/robots")
def robots(user: User = Depends(current_user)):
    from abr_orchestrator import store

    convs = store.list_conversations(_state(), owner=user.id)
    out = []
    for row in _robot_rows():
        chats = [conv for conv in convs if conv["robot"] == row["robot"]]
        out.append({
            **{key: row[key] for key in ("robot", "ip", "model", "reachable")},
            "note_count": len(store.list_notes(_state(), row["robot"], owner=user.id)),
            "chat_count": len(chats),
            "last_chat_at": chats[0]["updated_at"] if chats else None,
        })
    return out


@app.get("/api/robots/{robot}")
def robot_detail(robot: str, user: User = Depends(current_user)):
    from abr_orchestrator import store

    row = next((row for row in _robot_rows() if row["robot"] == robot), None)
    if row is None:
        raise HTTPException(404, "unknown robot")
    return {
        **{key: row[key] for key in ("robot", "ip", "model", "reachable", "active_driver", "last_finished")},
        "notes": store.list_notes(_state(), robot, owner=user.id),
        "conversations": store.list_conversations(_state(), robot, owner=user.id),
    }


@app.post("/api/robots/{robot}/notes")
async def add_robot_note(robot: str, request: Request, user: User = Depends(current_user)):
    from abr_orchestrator import store

    _robot_ip_or_404(robot)
    body = await request.json()
    note = store.add_note(_state(), robot, body.get("text") if isinstance(body, dict) else None, store._uname(user), owner=user.id)
    store.audit(_state(), user, "add_note", robot, note["id"])
    return note


@app.patch("/api/robots/{robot}/notes/{note_id}")
async def edit_robot_note(robot: str, note_id: str, request: Request, user: User = Depends(current_user)):
    from abr_orchestrator import store

    _robot_ip_or_404(robot)
    body = await request.json()
    note = store.update_note(_state(), note_id, robot, body.get("text") if isinstance(body, dict) else None, owner=user.id)
    store.audit(_state(), user, "edit_note", robot, note_id)
    return note


@app.delete("/api/robots/{robot}/notes/{note_id}")
def delete_robot_note(robot: str, note_id: str, user: User = Depends(current_user)):
    from abr_orchestrator import store

    _robot_ip_or_404(robot)
    store.delete_note(_state(), note_id, robot, owner=user.id)
    store.audit(_state(), user, "delete_note", robot, note_id)
    return Response(status_code=204)


@app.get("/api/robots/{robot}/runs/{run_id}")
async def robot_run(robot: str, run_id: str, user: User = Depends(current_user)):
    del user
    import httpx2 as httpx

    from abr_orchestrator import fleet as fleet_mod

    ip = _robot_ip_or_404(robot)
    async with httpx.AsyncClient() as client:
        body = await app.state.robots.run_detail(ip, run_id, client)
    if body["run"] is None:
        raise HTTPException(502 if not body["reachable"] else 404, "robot did not answer")
    body["robot"] = robot
    body["driver"] = fleet_mod.driver_for(_state(), robot, body["run"].get("createdAt"))
    return body


@app.get("/api/robots/{robot}/runs/{run_id}/commands")
async def robot_run_commands(robot: str, run_id: str, user: User = Depends(current_user)):
    del user
    import httpx2 as httpx

    ip = _robot_ip_or_404(robot)
    try:
        async with httpx.AsyncClient() as client:
            return await app.state.robots.run_commands(ip, run_id, client)
    except Exception:
        raise HTTPException(502, "robot did not answer") from None


@app.get("/api/robots/{robot}/runs/{run_id}/protocol")
async def robot_run_protocol(robot: str, run_id: str, user: User = Depends(current_user)):
    del user
    import re

    import httpx2 as httpx

    ip = _robot_ip_or_404(robot)
    try:
        async with httpx.AsyncClient() as client:
            found = await app.state.robots.protocol_file(ip, run_id, client)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from None
    except Exception as exc:
        raise HTTPException(502, f"could not read the protocol from {robot}: {exc}"[:300]) from None
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", found["file"]).strip("-") or "protocol.py"
    return Response(
        found["source"],
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@app.post("/api/fleet/{script_id}/start")
async def start_driver(script_id: str, request: Request, user: User = Depends(current_user)):
    from abr_orchestrator import store

    _require(user, _START_ROLES)
    body = {}
    if request.headers.get("content-length") not in (None, "0"):
        body = await request.json()
    try:
        run_id = abr_runner.enqueue(
            _state(),
            script_id,
            body.get("params") or {},
            requested_by=_user_label(user),
            reason=body.get("reason") or "",
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    store.audit(_state(), user, "start_run", script_id, run_id)
    return {"run_id": run_id}


@app.get("/api/fleet/{script_id}/parameters")
async def driver_parameters(script_id: str, user: User = Depends(current_user)):
    """The runtime parameters of a driver's forward and reverse protocols, read from its robot."""
    del user
    import importlib

    import httpx2 as httpx

    from abr_orchestrator import robots_api
    from abr_runner import custom_drivers
    from abr_runner.runner import CATALOG

    if script_id in dict(CATALOG):
        driver = importlib.import_module(f"protocol_runs.{script_id}")
    elif script_id in custom_drivers.registered(_state()):
        from utils import custom_driver

        driver = custom_driver.load(script_id)
    else:
        raise HTTPException(404, "unknown driver")
    legs = [(leg, launch.protocol_name, launch.date_added) for leg, launch in zip(("forward", "reverse"), driver.launches(None))]
    try:
        async with httpx.AsyncClient() as client:
            return await robots_api.protocol_parameters(driver.ROBOT_IP, legs, client)
    except Exception:
        raise HTTPException(502, f"{script_id} did not answer on port 31950") from None


@app.get("/api/robots/{robot}/protocols")
async def robot_protocols(robot: str, user: User = Depends(current_user)):
    """Every protocol on the robot as the ODD lists it: name and Date Added, newest first."""
    del user
    import httpx2 as httpx

    from abr_orchestrator import robots_api

    ip = _robot_ip_or_404(robot)
    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(f"http://{ip}:31950/protocols", headers={"opentrons-version": "*"}, timeout=10)
            response.raise_for_status()
            protocols = response.json()["data"]
    except Exception:
        raise HTTPException(502, f"{robot} did not answer on port 31950") from None
    return [
        {"protocol_id": p["id"], "name": robots_api._protocol_name({"data": p}), "date_added": robots_api._date_added(p["createdAt"])}
        for p in sorted(protocols, key=lambda p: p.get("createdAt") or "", reverse=True)
    ]


@app.get("/api/robots/{robot}/protocol-parameters")
async def robot_protocol_parameters(robot: str, name: str, date_added: str, user: User = Depends(current_user)):
    """The runtime parameters of one protocol on the robot, picked like a driver picks it."""
    del user
    import httpx2 as httpx

    from abr_orchestrator import robots_api

    ip = _robot_ip_or_404(robot)
    try:
        async with httpx.AsyncClient() as client:
            (found,) = await robots_api.protocol_parameters(ip, [("forward", name, date_added)], client)
    except Exception:
        raise HTTPException(502, f"{robot} did not answer on port 31950") from None
    return found


@app.get("/api/automations")
def list_automations(user: User = Depends(current_user)):
    from abr_runner import automations

    return automations.list_automations(_state(), owner=user.id)


@app.post("/api/automations")
async def create_automation(request: Request, user: User = Depends(current_user)):
    from abr_orchestrator import store
    from abr_runner import automations

    _require(user, _START_ROLES)
    try:
        saved = automations.save_automation(_state(), await request.json(), by=_user_label(user), owner=user.id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    store.audit(_state(), user, "create_automation", saved["automation_id"], saved["name"])
    return saved


@app.put("/api/automations/{automation_id}")
async def edit_automation(automation_id: str, request: Request, user: User = Depends(current_user)):
    from abr_orchestrator import store
    from abr_runner import automations

    _require(user, _START_ROLES)
    try:
        saved = automations.save_automation(_state(), await request.json(), automation_id, owner=user.id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    except LookupError:
        raise HTTPException(404, "not found") from None
    store.audit(_state(), user, "edit_automation", automation_id, saved["name"])
    return saved


@app.delete("/api/automations/{automation_id}")
def delete_automation(automation_id: str, user: User = Depends(current_user)):
    from abr_orchestrator import store
    from abr_runner import automations

    _require(user, _START_ROLES)
    try:
        automations.delete_automation(_state(), automation_id, owner=user.id)
    except LookupError:
        raise HTTPException(404, "not found") from None
    store.audit(_state(), user, "delete_automation", automation_id, None)
    return Response(status_code=204)


@app.post("/api/automations/{automation_id}/run")
def run_automation(automation_id: str, user: User = Depends(current_user)):
    from abr_orchestrator import store
    from abr_runner import automations

    _require(user, _START_ROLES)
    try:
        automation = automations.get_automation(_state(), automation_id, owner=user.id)
        started = automations.fire(_state(), automation, by=_user_label(user))
    except LookupError:
        raise HTTPException(404, "not found") from None
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    store.audit(_state(), user, "run_automation", automation_id, json.dumps(started))
    return {"started": started}


@app.get("/api/custom-drivers")
def list_custom_drivers(robot: str | None = None, user: User = Depends(current_user)):
    from abr_runner import custom_drivers

    return custom_drivers.list_drivers(_state(), owner=user.id, robot=robot)


@app.post("/api/custom-drivers")
async def create_custom_driver(request: Request, user: User = Depends(current_user)):
    from abr_orchestrator import store
    from abr_runner import custom_drivers

    _require(user, _START_ROLES)
    body = await request.json()
    try:
        saved = custom_drivers.save_driver(
            _state(), body, robot_ip=_robot_ip(str(body.get("robot") or "")), by=_user_label(user), owner=user.id
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    store.audit(_state(), user, "create_custom_driver", saved["driver_id"], saved["name"])
    return saved


@app.post("/api/custom-drivers/brief")
async def custom_driver_brief(request: Request, user: User = Depends(current_user)):
    """What someone typed about a driver, as a structured brief for the custom-driver agent."""
    from abr_orchestrator import driver_brief

    _require(user, _START_ROLES)
    body = await request.json()
    robot, text = str(body.get("robot") or ""), str(body.get("text") or "").strip()
    if not text:
        raise HTTPException(400, "say what the driver should do")
    protocols = await robot_protocols(robot, user)
    try:
        return {"robot": robot, "brief": await driver_brief.write(robot, protocols, text)}
    except Exception as exc:
        raise HTTPException(502, f"the brief model did not answer ({type(exc).__name__}); try again") from None


@app.put("/api/custom-drivers/{driver_id}")
async def edit_custom_driver(driver_id: str, request: Request, user: User = Depends(current_user)):
    from abr_orchestrator import store
    from abr_runner import custom_drivers

    _require(user, _START_ROLES)
    body = await request.json()
    try:
        saved = custom_drivers.save_driver(
            _state(), body, driver_id, robot_ip=_robot_ip(str(body.get("robot") or "")), by=_user_label(user), owner=user.id
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    except LookupError:
        raise HTTPException(404, "not found") from None
    store.audit(_state(), user, "edit_custom_driver", driver_id, saved["name"])
    return saved


@app.post("/api/custom-drivers/{driver_id}/approve")
def approve_custom_driver(driver_id: str, user: User = Depends(current_user)):
    """Make the draft the version the runner runs. Python from the agent needs a developer or admin."""
    from abr_orchestrator import store
    from abr_runner import custom_drivers

    _require(user, _START_ROLES)
    try:
        if custom_drivers.get_driver(_state(), driver_id, owner=user.id)["kind"] == "code":
            _require(user, ("developer", "admin"))
        saved = custom_drivers.approve_driver(_state(), driver_id, _user_label(user), owner=user.id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    except LookupError:
        raise HTTPException(404, "not found") from None
    store.audit(_state(), user, "approve_custom_driver", driver_id, saved["script_id"])
    return saved


@app.delete("/api/custom-drivers/{driver_id}")
def delete_custom_driver(driver_id: str, user: User = Depends(current_user)):
    from abr_orchestrator import store
    from abr_runner import custom_drivers

    _require(user, _START_ROLES)
    try:
        custom_drivers.delete_driver(_state(), driver_id, owner=user.id)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    except LookupError:
        raise HTTPException(404, "not found") from None
    store.audit(_state(), user, "delete_custom_driver", driver_id, None)
    return Response(status_code=204)


@app.get("/api/runs")
def runs(
    script_id: str | None = None,
    status: str | None = None,
    since: str | None = None,
    until: str | None = None,
    cursor: str | None = None,
    limit: int = 20,
    user: User = Depends(current_user),
):
    del user
    return abr_runner.query_runs(_state(), script_id, status, since, until, limit, cursor)


@app.get("/api/runs/all")
def every_run(user: User = Depends(current_user)):
    del user
    from abr_orchestrator import fleet as fleet_mod

    protocol = app.state.robots.snapshot() if getattr(app.state, "robots", None) else {}
    return fleet_mod.all_runs(_state(), protocol)


@app.get("/api/runs/{run_id}")
def one_run(run_id: str, user: User = Depends(current_user)):
    del user
    try:
        run = abr_runner.get_run(_state(), run_id)
    except ValueError:
        raise HTTPException(404, "not found") from None
    run["metrics"] = abr_runner.get_metrics(_state(), [run_id]).get(run_id, {})
    return run


@app.get("/api/runs/{run_id}/robot-runs")
def driver_robot_runs(run_id: str, user: User = Depends(current_user)):
    del user
    from abr_orchestrator import fleet as fleet_mod

    protocol = app.state.robots.snapshot() if getattr(app.state, "robots", None) else {}
    try:
        return fleet_mod.robot_runs_for(_state(), run_id, protocol)
    except ValueError:
        raise HTTPException(404, "not found") from None


@app.get("/api/runs/{run_id}/events")
def run_events(run_id: str, user: User = Depends(current_user)):
    del user
    from abr_orchestrator import fleet as fleet_mod

    try:
        return fleet_mod.run_events(_state(), run_id)
    except ValueError:
        raise HTTPException(404, "not found") from None


@app.get("/api/runs/{run_id}/stdout")
def run_stdout(run_id: str, tail: int = 400, user: User = Depends(current_user)):
    del user
    from abr_orchestrator import fleet as fleet_mod

    try:
        return fleet_mod.run_logs(_state(), run_id, "stdout", tail)
    except ValueError:
        raise HTTPException(404, "not found") from None


@app.get("/api/runs/{run_id}/stderr")
def run_stderr(run_id: str, tail: int = 200, user: User = Depends(current_user)):
    del user
    from abr_orchestrator import fleet as fleet_mod

    try:
        return fleet_mod.run_logs(_state(), run_id, "stderr", tail)
    except ValueError:
        raise HTTPException(404, "not found") from None


@app.post("/api/runs/{run_id}/cancel")
def cancel_run(run_id: str, user: User = Depends(current_user)):
    from abr_orchestrator import store

    _require(user, _CANCEL_ROLES)
    try:
        abr_runner.get_run(_state(), run_id)
    except ValueError:
        raise HTTPException(404, "not found") from None
    abr_runner.request_cancel(_state(), run_id, requested_by=_user_label(user))
    store.audit(_state(), user, "cancel_request", run_id, "direct")
    return {"status": "cancel_requested", "run_id": run_id}


@app.get("/api/summaries")
def summaries(robot: str | None = None, since: str | None = None, user: User = Depends(current_user)):
    del user
    from abr_orchestrator import fleet as fleet_mod

    return fleet_mod.list_summaries(_state(), robot, since)


@app.get("/api/summaries/{name}")
def summary_file(name: str, user: User = Depends(current_user)):
    del user
    from abr_orchestrator import fleet as fleet_mod

    try:
        text = fleet_mod.read_summary_file(name)
    except ValueError:
        raise HTTPException(404, "not found") from None
    return PlainTextResponse(text)


@app.get("/api/artifacts")
def artifacts(q: str = "", user: User = Depends(current_user)):
    from abr_orchestrator import store

    return store.list_artifacts(_state(), q, owner=user.id)


@app.get("/api/artifacts/{artifact_id}")
def artifact(artifact_id: str, user: User = Depends(current_user)):
    from abr_orchestrator import store

    row = store.get_artifact(_state(), artifact_id, owner=user.id)
    return {key: row[key] for key in ("id", "title", "content", "created_by", "created_at", "filename")}


@app.get("/api/artifacts/{artifact_id}/download")
def artifact_download(artifact_id: str, user: User = Depends(current_user)):
    import re

    from abr_orchestrator import store

    row = store.get_artifact(_state(), artifact_id, owner=user.id)
    if row["filename"]:
        name = re.sub(r"[^A-Za-z0-9._-]+", "-", row["filename"]).strip("-") or "file"
        return Response(
            row["content"],
            media_type="application/octet-stream",
            headers={"Content-Disposition": f'attachment; filename="{name}"'},
        )
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", row["title"]).strip("-") or "document"
    return PlainTextResponse(
        row["content"],
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}.md"'},
    )


@app.get("/api/agents")
def agents(user: User = Depends(current_user)):
    del user
    from abr_orchestrator import agents_catalog

    return agents_catalog.catalog(_state())


@app.get("/api/agents/{name}/invocations")
def agent_invocations(
    name: str,
    since: str | None = None,
    cursor: str | None = None,
    user: User = Depends(current_user),
):
    del user
    from abr_orchestrator import agents_catalog

    return agents_catalog.invocations(_state(), name, since, cursor)


@app.get("/api/live")
async def live(request: Request, user: User = Depends(current_user)):
    del user
    from abr_orchestrator import live as live_mod

    async def disconnected() -> bool:
        return await request.is_disconnected()

    return StreamingResponse(
        live_mod.live_frames(_state(), disconnected),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/{path:path}")
def frontend(path: str):
    root = _static_dir()
    if not root.is_dir():
        raise HTTPException(404, "frontend is not built")
    target = (root / path).resolve() if path else root / "index.html"
    if not str(target).startswith(str(root.resolve())):
        raise HTTPException(404, "not found")
    index = root / "index.html"
    if target.is_file() and target.resolve() != index.resolve():
        return FileResponse(target)
    # index.html names the hashed bundles, so a cached copy keeps loading the old app after a rebuild.
    if index.is_file():
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
    raise HTTPException(404, "not found")
