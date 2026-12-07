"""Agents SDK stream events to AI SDK UI message parts.

Importing this module does not load the model, the sandbox, or the agent.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
import os
import re
import time
import uuid
from dataclasses import dataclass, field

logger = logging.getLogger("abr_orchestrator.stream")

_OUTPUT_CAP = 200_000
_END = object()
_REASONING = "\0reasoning"
_SEEN_UNKNOWN: set[str] = set()
_SECRET = re.compile(r"(?i)(api[_-]?key|token|secret|password|authorization)(\s*[:=]\s*)\S+")
_TOOL_ERROR_PREFIX = "An error occurred while running the tool."


@dataclass
class TurnState:
    result: object = None
    sandbox: object = None
    chunks: list = field(default_factory=list)
    invocation: object = None


def sse(part: dict) -> str:
    return "data: " + json.dumps(part, separators=(",", ":"), default=str) + "\n\n"


def _redact(text: str) -> str:
    text = _SECRET.sub(r"\1\2[redacted]", text)
    for value in os.environ.values():
        if value and len(value) >= 8 and value in text:
            text = text.replace(value, "[redacted]")
    return text


def plain_error(exc: BaseException) -> str:
    logger.warning("stream error %s", type(exc).__name__)
    status = getattr(exc, "status", None)
    if isinstance(exc, PermissionError) or (type(exc).__name__ == "StoreError" and status == 403):
        return "You do not have permission to do that."
    if type(exc).__name__ == "StoreError" and status == 404:
        return "That approval is no longer available."
    if type(exc).__name__ == "MaxTurnsExceeded":
        return "The assistant reached its turn limit."
    if isinstance(exc, TimeoutError):
        return "The request timed out."
    if getattr(exc, "status_code", None) == 400:
        return "The model rejected the request, most likely because the message is too long. Shorten it and send it again."
    line = (str(exc).splitlines() or [""])[0]
    if not line or line.startswith("Traceback") or line.startswith('File "'):
        return "The assistant hit an internal error."
    return f"The assistant hit an error: {_redact(line)[:180]}."


def _attr(obj, name):
    if obj is None:
        return None
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


def _call_id(item) -> str:
    for source in (item, _attr(item, "raw_item")):
        cid = _attr(source, "call_id") or _attr(source, "id")
        if cid:
            return str(cid)
    return ""


def _tool_name(item) -> str:
    for source in (item, _attr(item, "raw_item")):
        name = _attr(source, "tool_name") or _attr(source, "name")
        if name:
            return str(name)
    return "unknown"


def _args(item) -> dict:
    raw = _attr(item, "arguments")
    if raw is None:
        raw = _attr(_attr(item, "raw_item"), "arguments")
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw:
        try:
            loaded = json.loads(raw)
        except json.JSONDecodeError:
            return {"raw": raw}
        return loaded if isinstance(loaded, dict) else {"value": loaded}
    return {}


def approval_call(item) -> tuple[str, str, dict]:
    return _call_id(item), _tool_name(item), _args(item)


def approval_response_in(message: dict) -> dict | None:
    """Prefer a tool part's approval.id; otherwise a message approval field.
    A message can carry earlier decisions too (their tools already ran), so the part still in
    approval-responded is the one just decided."""
    if not isinstance(message, dict):
        return None
    parts = [part for part in message.get("parts") or message.get("content") or [] if isinstance(part, dict)]
    parts.sort(key=lambda part: part.get("state") != "approval-responded")
    for part in parts:
        approval = part.get("approval")
        if isinstance(approval, dict) and "id" in approval and "approved" in approval:
            return {"approvalId": approval["id"], "approved": bool(approval["approved"])}
    body = message.get("approval")
    if isinstance(body, dict) and "approvalId" in body and "approved" in body:
        return {"approvalId": body["approvalId"], "approved": bool(body["approved"])}
    return None


def text_of(message: dict) -> str:
    if not isinstance(message, dict):
        return ""
    parts = message.get("parts") or message.get("content") or []
    bits = [
        part.get("text") or ""
        for part in parts
        if isinstance(part, dict) and part.get("type") == "text"
    ]
    if not bits and isinstance(message.get("text"), str):
        return message["text"]
    return "".join(bits)


def _remember_unknown(kind: str) -> None:
    if kind not in _SEEN_UNKNOWN:
        _SEEN_UNKNOWN.add(kind)
        logger.info("ignored stream event %s", kind)


def _reasoning_open(call_of_item: dict) -> set:
    bucket = call_of_item.get(_REASONING)
    if not isinstance(bucket, set):
        bucket = set()
        call_of_item[_REASONING] = bucket
    return bucket


def _present_output(value):
    if isinstance(value, str):
        blob = value.encode("utf-8", "replace")
        if len(blob) > _OUTPUT_CAP:
            return blob[:_OUTPUT_CAP].decode("utf-8", "replace"), True
        try:
            return json.loads(value), False
        except json.JSONDecodeError:
            return value, False
    try:
        blob = json.dumps(value, default=str).encode()
    except TypeError:
        blob = str(value).encode("utf-8", "replace")
        value = blob.decode("utf-8", "replace")
    if len(blob) > _OUTPUT_CAP:
        return blob[:_OUTPUT_CAP].decode("utf-8", "replace"), True
    return value, False


def _failure_text(item) -> str | None:
    err = _attr(item, "error")
    if err is None:
        err = _attr(item, "errorText")
    raw = _attr(item, "raw_item")
    status = _attr(raw, "status")
    output = _attr(item, "output")
    text = output if isinstance(output, str) else ""
    failed = bool(err) or status == "failed" or text.startswith(_TOOL_ERROR_PREFIX)
    if not failed:
        return None
    line = err if isinstance(err, str) and err else text
    line = (str(line or "The tool failed.").splitlines() or ["The tool failed."])[0]
    if line.startswith("Traceback") or line.startswith('File "'):
        return "The tool failed."
    return _redact(line)[:500]


def _raw(data, text_open: set, call_of_item: dict) -> list[dict]:
    dtype = _attr(data, "type")
    if dtype == "response.created":
        return [{"type": "start-step"}]
    if dtype == "response.output_item.added":
        item = _attr(data, "item")
        if _attr(item, "type") != "function_call":
            return []
        item_id = _attr(item, "id")
        call_id = _attr(item, "call_id")
        if item_id and call_id:
            call_of_item[item_id] = call_id
        if not call_id:
            return []
        return [{"type": "tool-input-start", "toolCallId": call_id, "toolName": _attr(item, "name")}]
    if dtype == "response.function_call_arguments.delta":
        call_id = call_of_item.get(_attr(data, "item_id"))
        if not call_id or call_id == _REASONING:
            return []
        return [{"type": "tool-input-delta", "toolCallId": call_id, "inputTextDelta": _attr(data, "delta") or ""}]
    if dtype == "response.output_text.delta":
        item_id = _attr(data, "item_id") or "text"
        parts = []
        if item_id not in text_open:
            text_open.add(item_id)
            parts.append({"type": "text-start", "id": item_id})
        parts.append({"type": "text-delta", "id": item_id, "delta": _attr(data, "delta") or ""})
        return parts
    if dtype == "response.output_text.done":
        item_id = _attr(data, "item_id") or "text"
        text_open.discard(item_id)
        return [{"type": "text-end", "id": item_id}]
    if dtype == "response.reasoning_summary_text.delta":
        item_id = _attr(data, "item_id") or "reasoning"
        parts = []
        if item_id not in _reasoning_open(call_of_item):
            _reasoning_open(call_of_item).add(item_id)
            parts.append({"type": "reasoning-start", "id": item_id})
        parts.append({"type": "reasoning-delta", "id": item_id, "delta": _attr(data, "delta") or ""})
        return parts
    if dtype == "response.reasoning_summary_text.done":
        item_id = _attr(data, "item_id") or "reasoning"
        if item_id not in _reasoning_open(call_of_item):
            return []
        _reasoning_open(call_of_item).discard(item_id)
        return [{"type": "reasoning-end", "id": item_id}]
    if dtype == "response.completed":
        parts = [{"type": "reasoning-end", "id": rid} for rid in list(_reasoning_open(call_of_item))]
        _reasoning_open(call_of_item).clear()
        parts.append({"type": "finish-step"})
        return parts
    _remember_unknown(f"raw:{dtype}")
    return []


def _tool_input_part(item, inputs_sent: set) -> list[dict]:
    call_id, name, args = approval_call(item)
    if not call_id or call_id in inputs_sent:
        return []
    inputs_sent.add(call_id)
    return [{"type": "tool-input-available", "toolCallId": call_id, "toolName": name, "input": args}]


def translate(ev, text_open: set, call_of_item: dict, inputs_sent: set) -> list[dict]:
    etype = getattr(ev, "type", None)
    if etype == "raw_response_event":
        return _raw(getattr(ev, "data", None), text_open, call_of_item)
    if etype == "run_item_stream_event":
        name = getattr(ev, "name", None)
        item = getattr(ev, "item", None)
        if name == "tool_called":
            return _tool_input_part(item, inputs_sent)
        if name == "tool_output":
            parts = _tool_input_part(item, inputs_sent)
            call_id = _call_id(item)
            failed = _failure_text(item)
            if failed is not None:
                parts.append({"type": "tool-output-error", "toolCallId": call_id, "errorText": failed})
                return parts
            output, truncated = _present_output(_attr(item, "output"))
            part = {"type": "tool-output-available", "toolCallId": call_id, "output": output}
            if truncated:
                part["truncated"] = True
            parts.append(part)
            artifact = output.get("artifact") if isinstance(output, dict) else None
            if isinstance(artifact, dict) and artifact.get("id"):
                parts.append({"type": "data-artifact", "data": artifact})
            return parts
        _remember_unknown(f"run_item:{name}")
        return []
    if etype == "agent_updated_stream_event":
        agent = getattr(ev, "new_agent", None)
        return [{"type": "data-agent", "data": {"name": getattr(agent, "name", None)}}]
    _remember_unknown(str(etype))
    return []


def approval_parts(item, approval_id: str, inputs_sent: set) -> list[dict]:
    parts = _tool_input_part(item, inputs_sent)
    call_id = _call_id(item)
    parts.append({"type": "tool-approval-request", "toolCallId": call_id, "approvalId": approval_id})
    return parts


async def _disconnected(request) -> bool:
    fn = getattr(request, "is_disconnected", None)
    if fn is None:
        return False
    result = fn()
    if inspect.isawaitable(result):
        return bool(await result)
    return bool(result)


def _state_dir():
    from abr_runner.runner import _state

    return _state()


def _context(user, conv_id: str):
    try:
        from abr_orchestrator.context import OrchestratorContext
    except ImportError:
        from dataclasses import dataclass as dc

        @dc
        class OrchestratorContext:
            user_id: str
            role: str
            conversation_id: str
            background: bool = False
            name: str = ""

    return OrchestratorContext(
        user_id=user.id, role=user.role, conversation_id=conv_id, background=True, name=getattr(user, "name", "")
    )


def _max_turns() -> int:
    try:
        from abr_orchestrator.model import load_config

        return int(load_config().max_turns)
    except Exception:
        return 10


def _context_window() -> int:
    try:
        from abr_orchestrator.model import load_config

        return int(load_config().context_window)
    except Exception:
        return 400_000


def _start_invocation(user):
    # agent.activity.start_invocation(agent, trigger=None, robot_ip="") -> int | None
    try:
        from agent.activity import start_invocation
    except ImportError:
        return None
    return start_invocation("orchestrator", f"user:{user.id}")


async def _drop_unanswered(session) -> None:
    """The SDK saves a turn's input (snapshot, then user message) before calling the model, so a
    failed call leaves it at the session's end and every later turn resends it. A reply never ends
    in a user or developer item, so those at the end were never answered."""
    try:
        while (tail := await session.get_items(limit=1)) and tail[0].get("role") in ("user", "developer"):
            await session.pop_item()
    except Exception:
        logger.warning("could not drop the unanswered input")


async def _resume_approval(run_input, agent, user, state_dir, conv_id: str):
    """Return (model_input, denied call ids, the decided call) when run_input is an approval decision.
    The resumed run's items for that call carry no name or arguments, so the call comes from the approval row."""
    if not (isinstance(run_input, tuple) and len(run_input) == 2 and run_input[0] == "approval"):
        return run_input, set(), None
    from agents.run_state import RunState

    from abr_orchestrator import store

    decision = run_input[1]
    state_json, row = store.load_pending(state_dir, decision["approvalId"], user)
    if not isinstance(state_json, dict):
        raise store.StoreError("approval cannot be resumed", 409)
    run_state = await RunState.from_json(
        agent,
        state_json,
        context_override={"user_id": user.id, "role": user.role, "conversation_id": conv_id},
    )
    wanted = row.get("tool_call_id")
    items = list(run_state.get_interruptions() or [])
    item = next((candidate for candidate in items if _call_id(candidate) == wanted), None)
    if item is None and len(items) == 1:
        item = items[0]
    if item is None:
        raise store.StoreError("approval cannot be resumed", 409)
    approved = bool(decision.get("approved"))
    (run_state.approve if approved else run_state.reject)(item)
    store.decide(state_dir, decision["approvalId"], user, approved)
    call = {"call_id": wanted or _call_id(item), "tool_name": row.get("tool_name"), "arguments": row.get("input")}
    return run_state, set() if approved else {call["call_id"]}, call


async def stream_turn(conv, user, run_input, request, state: TurnState, denied_call_ids=None, title_from=None, lead_parts=()):
    from agents import Runner
    from agents.exceptions import MaxTurnsExceeded
    from agents.run import RunConfig
    from agents.sandbox import SandboxRunConfig

    from abr_orchestrator import store
    from abr_orchestrator.agent import driver_builder, orchestrator, with_snapshot
    from abr_orchestrator.context_meter import ContextMeter
    from abr_orchestrator.sandbox import client as sandbox_client

    state_dir = _state_dir()
    max_turns = _max_turns()
    conv_id = conv["id"] if isinstance(conv, dict) else conv.id
    text_open: set[str] = set()
    call_of_item: dict = {}
    inputs_sent: set[str] = set()
    pump = None
    session = None
    denied = set(denied_call_ids or ())
    began = time.monotonic()
    namer = None
    if title_from:
        from abr_orchestrator.titles import name_conversation

        namer = asyncio.create_task(name_conversation(state_dir, conv_id, title_from))

    def emit(part):
        state.chunks.append(part)
        return sse(part)

    meter = None
    shown = None

    def context_parts():
        nonlocal shown
        if meter is None or meter.latest is shown:
            return []
        shown = meter.latest
        return [emit({"type": "data-context", "id": "context", "data": shown})]

    try:
        try:
            yield emit({"type": "start", "messageId": f"msg_{uuid.uuid4().hex}"})
            for part in lead_parts:
                yield emit(part)
            ctx = _context(user, conv_id)
            if isinstance(run_input, tuple):
                ctx.answers = run_input[1].get("answers")
            build = driver_builder if isinstance(conv, dict) and conv.get("agent") == "custom_driver" else orchestrator
            agent = build(user.id, user.role)
            run_input, extra_denied, decided = await _resume_approval(run_input, agent, user, state_dir, conv_id)
            for part in _tool_input_part(decided, inputs_sent):
                yield emit(part)
            denied.update(extra_denied)
            for call_id in denied:
                if call_id:
                    yield emit({"type": "tool-output-denied", "toolCallId": call_id})
            session = store.sdk_session(state_dir, conv_id)
            sandbox = await sandbox_client().create(manifest=agent.default_manifest)
            state.sandbox = sandbox
            await sandbox.start()
            state.invocation = _start_invocation(user)
            meter = ContextMeter(sandbox, _context_window())
            state.result = result = Runner.run_streamed(
                agent,
                with_snapshot(run_input, user.id, user.role, conv.get("robot") if isinstance(conv, dict) else None),
                context=ctx,
                session=session,
                max_turns=max_turns,
                hooks=meter,
                run_config=RunConfig(sandbox=SandboxRunConfig(session=sandbox)),
            )
            queue: asyncio.Queue = asyncio.Queue()

            async def pump_events():
                try:
                    async for ev in result.stream_events():
                        await queue.put(ev)
                except Exception as exc:
                    await queue.put(exc)
                finally:
                    await queue.put(_END)

            pump = asyncio.create_task(pump_events())
            silent = 0
            while True:
                if await _disconnected(request):
                    result.cancel()
                    yield emit({"type": "abort", "reason": "client disconnected"})
                    break
                try:
                    ev = await asyncio.wait_for(queue.get(), 1)
                except asyncio.TimeoutError:
                    silent += 1
                    if silent >= 15:
                        yield ": ping\n\n"
                        silent = 0
                    continue
                silent = 0
                if ev is _END:
                    err = getattr(result, "run_loop_exception", None)
                    if err:
                        raise err
                    break
                if isinstance(ev, Exception):
                    raise ev
                for part in translate(ev, text_open, call_of_item, inputs_sent):
                    if part["type"] == "text-start":
                        # The UI reads the stamp before the answer's text as "Thought for N seconds".
                        ms = round((time.monotonic() - began) * 1000)
                        yield emit({"type": "data-elapsed", "data": {"ms": ms}})
                    yield emit(part)
                for frame in context_parts():
                    yield frame
            if not await _disconnected(request):
                for item in getattr(result, "interruptions", None) or []:
                    call_id, name, args = approval_call(item)
                    approval_id = store.save_pending(
                        state_dir, conv, user, result, item, call_id, name, args
                    )
                    for part in approval_parts(item, approval_id, inputs_sent):
                        yield emit(part)
        except MaxTurnsExceeded:
            yield emit({"type": "data-turn-limit", "data": {"maxTurns": max_turns}})
        except Exception as exc:
            if session is not None:
                await _drop_unanswered(session)
            yield emit({"type": "error", "errorText": plain_error(exc)})
    finally:
        if pump is not None:
            pump.cancel()
            try:
                await pump
            except (asyncio.CancelledError, Exception):
                pass
    for frame in context_parts():
        yield frame
    for item_id in list(text_open):
        yield emit({"type": "text-end", "id": item_id})
    for item_id in list(_reasoning_open(call_of_item)):
        yield emit({"type": "reasoning-end", "id": item_id})
    if namer is not None:
        try:
            title = await asyncio.wait_for(asyncio.shield(namer), 10)
        except asyncio.TimeoutError:
            title = None
        if title:
            yield sse({"type": "data-title", "data": {"title": title}, "transient": True})
    yield emit({"type": "data-timing", "data": {"ms": round((time.monotonic() - began) * 1000)}})
    yield emit({"type": "finish"})
    yield "data: [DONE]\n\n"


async def _stop_sandbox(sandbox) -> None:
    if sandbox is None:
        return
    import importlib

    try:
        mod = importlib.import_module("abr_orchestrator.sandbox")
    except ImportError:
        return
    stop = getattr(mod, "stop_session", None)
    if stop is None:
        return
    result = stop(sandbox)
    if inspect.isawaitable(result):
        await result


def _finish_invocation(invocation, ok: bool) -> None:
    if invocation is None:
        return
    try:
        from agent.activity import finish_invocation
    except ImportError:
        return
    finish_invocation(invocation, ok)


async def stream_turn_safe(conv, user, run_input, request, denied_call_ids=None, title_from=None, lead_parts=()):
    from abr_orchestrator import jobs

    state = TurnState()
    conv_id = conv["id"] if isinstance(conv, dict) else conv.id
    jobs.turn_started(conv_id)
    try:
        async for frame in stream_turn(conv, user, run_input, request, state, denied_call_ids, title_from, lead_parts):
            yield frame
    finally:
        result = state.result
        if result is not None and not getattr(result, "is_complete", False):
            try:
                result.cancel()
            except Exception:
                logger.warning("result cancel failed")
        try:
            from abr_orchestrator import store

            store.append_turn(_state_dir(), conv, state.chunks)
        except Exception:
            logger.warning("append_turn failed")
        try:
            _finish_invocation(state.invocation, result is not None)
        except Exception:
            logger.warning("finish_invocation failed")
        try:
            await _stop_sandbox(state.sandbox)
        except Exception:
            logger.warning("stop_session failed")
        jobs.turn_ended(conv_id)


class _StopFlag:
    """Takes the request's place in stream_turn, so only Stop ends a turn, not a dropped connection."""

    def __init__(self):
        self.stopped = False

    def is_disconnected(self) -> bool:
        return self.stopped


@dataclass
class LiveTurn:
    frames: list = field(default_factory=list)
    done: bool = False
    stop: _StopFlag = field(default_factory=_StopFlag)
    changed: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task | None = None


_live: dict[str, LiveTurn] = {}  # conversation id -> the turn streaming in it


async def _busy_frames():
    yield sse({"type": "start", "messageId": f"msg_{uuid.uuid4().hex}"})
    yield sse({"type": "error", "errorText": "The assistant is still answering in this chat. Wait for it to finish, or stop it, then send again."})
    yield sse({"type": "finish"})
    yield "data: [DONE]\n\n"


def start_turn(conv, user, run_input, title_from=None, lead_parts=()) -> LiveTurn:
    """Run a chat turn in the background, so it outlives the page that started it.
    While a turn is streaming in the chat, another is refused and the first carries on."""
    conv_id = conv["id"] if isinstance(conv, dict) else conv.id
    turn = LiveTurn()
    # ponytail: per-process dict, so two server processes sharing a database could still race.
    if conv_id in _live:
        frames = _busy_frames()
    else:
        _live[conv_id] = turn
        frames = stream_turn_safe(conv, user, run_input, turn.stop, title_from=title_from, lead_parts=lead_parts)

    async def run():
        try:
            async for frame in frames:
                turn.frames.append(frame)
                turn.changed.set()
        finally:
            turn.done = True
            turn.changed.set()
            if _live.get(conv_id) is turn:
                del _live[conv_id]

    turn.task = asyncio.create_task(run())
    return turn


def live_turn(conv_id: str) -> LiveTurn | None:
    return _live.get(conv_id)


def stop_turn(conv_id: str) -> None:
    turn = _live.get(conv_id)
    if turn is not None:
        turn.stop.stopped = True


async def follow(turn: LiveTurn):
    """Every frame of the turn from its start, then new ones as they come, until it ends."""
    sent = 0
    while True:
        while sent < len(turn.frames):
            yield turn.frames[sent]
            sent += 1
        if turn.done:
            return
        turn.changed.clear()
        await turn.changed.wait()
