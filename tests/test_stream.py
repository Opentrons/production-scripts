"""python tests/test_stream.py"""

import asyncio
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import abr_orchestrator.stream as stream
from abr_orchestrator.store import fold_chunks


class Ev:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


class BadRequest(Exception):
    status_code = 400


def _raw(data_type, **fields):
    return Ev(type="raw_response_event", data=Ev(type=data_type, **fields))


def main():
    assert "abr_orchestrator.agent" not in sys.modules

    text_open, calls, sent = set(), {}, set()
    parts = []
    parts += stream.translate(_raw("response.output_text.delta", item_id="m1", delta="Hi"), text_open, calls, sent)
    parts += stream.translate(_raw("response.output_text.delta", item_id="m1", delta="!"), text_open, calls, sent)
    parts += stream.translate(_raw("response.output_text.done", item_id="m1"), text_open, calls, sent)
    assert [part["type"] for part in parts] == ["text-start", "text-delta", "text-delta", "text-end"]
    assert parts[1]["delta"] == "Hi" and parts[2]["delta"] == "!"
    assert "m1" not in text_open

    assert stream.translate(_raw("response.created"), set(), {}, set()) == [{"type": "start-step"}]
    assert stream.translate(_raw("response.completed"), set(), {}, set()) == [{"type": "finish-step"}]

    item = Ev(type="function_call", id="item_1", call_id="call_9", name="file_ticket")
    started = stream.translate(_raw("response.output_item.added", item=item), set(), calls, sent)
    assert started[0]["toolCallId"] == "call_9"
    assert calls["item_1"] == "call_9"
    delta = stream.translate(_raw("response.function_call_arguments.delta", item_id="item_1", delta="{"), set(), calls, sent)
    assert delta[0] == {"type": "tool-input-delta", "toolCallId": "call_9", "inputTextDelta": "{"}

    output = Ev(output='{"n": 1}', raw_item={"call_id": "call_1", "name": "query_runs"})
    early = stream.translate(Ev(type="run_item_stream_event", name="tool_output", item=output), set(), {}, set())
    assert [part["type"] for part in early] == ["tool-input-available", "tool-output-available"]
    assert early[0]["toolCallId"] == early[1]["toolCallId"] == "call_1"
    assert early[1]["output"] == {"n": 1}

    made = Ev(output='{"summary": "s", "artifact": {"id": "art_1", "title": "T"}}', raw_item={"call_id": "call_a"})
    attached = stream.translate(Ev(type="run_item_stream_event", name="tool_output", item=made), set(), {}, {"call_a"})
    assert attached[-1] == {"type": "data-artifact", "data": {"id": "art_1", "title": "T"}}
    folded = fold_chunks(attached)["parts"]
    assert folded[-1] == {"type": "data-artifact", "data": {"id": "art_1", "title": "T"}}

    huge = Ev(output="x" * 200_001, raw_item={"call_id": "call_1"})
    capped = stream.translate(
        Ev(type="run_item_stream_event", name="tool_output", item=huge),
        set(),
        {},
        {"call_1"},
    )
    assert capped[0]["truncated"] is True
    assert len(capped[0]["output"].encode()) == 200_000

    failed = Ev(output="boom", raw_item={"call_id": "call_err", "status": "failed"})
    err = stream.translate(Ev(type="run_item_stream_event", name="tool_output", item=failed), set(), {}, set())
    assert err[0]["type"] == "tool-input-available"
    assert err[1] == {"type": "tool-output-error", "toolCallId": "call_err", "errorText": "boom"}

    approval_item = Ev(call_id="call_9", name="file_ticket", arguments='{"run_id": "abc"}')
    approval = stream.approval_parts(approval_item, "ap_1", set())
    assert approval[0]["toolCallId"] == "call_9"
    assert approval[1] == {"type": "tool-approval-request", "toolCallId": "call_9", "approvalId": "ap_1"}
    assert stream.approval_call(approval_item)[0] == "call_9"

    unknown = Ev(type="not-a-real-event")
    assert stream.translate(unknown, set(), {}, set()) == []
    assert stream.translate(unknown, set(), {}, set()) == []

    agent = stream.translate(
        Ev(type="agent_updated_stream_event", new_agent=Ev(name="ABR Orchestrator")),
        set(),
        {},
        set(),
    )
    assert agent == [{"type": "data-agent", "data": {"name": "ABR Orchestrator"}}]

    message = {
        "approval": {"approvalId": "body", "approved": False},
        "parts": [
            {"type": "text", "text": "ok"},
            {"type": "tool-file_ticket", "approval": {"id": "from-tool", "approved": True}},
        ],
    }
    assert stream.approval_response_in(message) == {"approvalId": "from-tool", "approved": True}
    assert stream.approval_response_in({"approval": {"approvalId": "body", "approved": False}})["approvalId"] == "body"
    later = {"parts": [
        {"type": "tool-ask_question", "state": "output-available", "approval": {"id": "answered", "approved": True}},
        {"type": "tool-build_custom_driver", "state": "approval-responded", "approval": {"id": "just-now", "approved": False}},
    ]}
    assert stream.approval_response_in(later) == {"approvalId": "just-now", "approved": False}, "an earlier decision is not resent"
    assert stream.text_of(message) == "ok"
    assert stream.sse({"type": "finish"}).startswith("data:")

    os.environ["OPENAI_API_KEY"] = "super-secret-value"
    text = stream.plain_error(RuntimeError("OPENAI_API_KEY=super-secret-value blew up"))
    assert "super-secret-value" not in text
    assert "Traceback" not in text
    assert stream.plain_error(PermissionError("no")).startswith("You do not")
    assert "too long" in stream.plain_error(BadRequest("The provided request is not valid."))

    recorded = []
    recorded += stream.translate(_raw("response.output_text.delta", item_id="m1", delta="Hello "), set(), {}, set())
    open_ids = {"m1"}
    recorded += stream.translate(_raw("response.output_text.delta", item_id="m1", delta="lab"), open_ids, {}, set())
    recorded += stream.translate(_raw("response.output_text.done", item_id="m1"), open_ids, {}, set())
    folded = fold_chunks([{"type": "start", "messageId": "msg_recorded"}, *recorded])
    assert folded["id"] == "msg_recorded"
    assert folded["role"] == "assistant"
    assert folded["parts"] == [{"type": "text", "text": "Hello lab"}]

    asyncio.run(live_turns())
    asyncio.run(failed_input_dropped())
    asyncio.run(resumed_call_named())


async def resumed_call_named():
    from agents.run_state import RunState

    from abr_orchestrator import store

    class State:
        def get_interruptions(self):
            return [Ev(raw_item={"call_id": "call_n"})]

        def approve(self, item):
            pass

    row = {"tool_call_id": "call_n", "tool_name": "save_robot_note", "input": {"robot": "abr6", "text": "hi"}}

    async def from_json(*args, **kwargs):
        return State()

    saved = store.load_pending, store.decide, RunState.from_json
    store.load_pending, store.decide = (lambda *a: ({}, row)), (lambda *a: None)
    RunState.from_json = from_json
    try:
        user = Ev(id="u", role="operator")
        decision = ("approval", {"approvalId": "ap", "approved": True})
        _, denied, call = await stream._resume_approval(decision, None, user, None, "c1")
    finally:
        store.load_pending, store.decide, RunState.from_json = saved
    assert denied == set()
    sent = set()
    parts = stream._tool_input_part(call, sent)
    # The resumed run's output item names neither the tool nor its input.
    output = Ev(output='{"ok": true}', raw_item={"call_id": "call_n", "type": "function_call_output"})
    parts += stream.translate(Ev(type="run_item_stream_event", name="tool_output", item=output), set(), {}, sent)
    assert [part["type"] for part in parts] == ["tool-input-available", "tool-output-available"]
    tool = fold_chunks(parts)["parts"][0]
    assert tool["type"] == "tool-save_robot_note" and tool["input"] == row["input"]
    assert tool["state"] == "output-available"


async def failed_input_dropped():
    from abr_orchestrator import store

    with tempfile.TemporaryDirectory() as tmp:
        session = store.sdk_session(Path(tmp), "c1")
        answered = [
            {"role": "developer", "content": "snapshot"},
            {"role": "user", "content": "hi"},
            {"role": "assistant", "content": "hello"},
        ]
        await session.add_items(answered)
        # The SDK saved the next turn's input, then the model call failed.
        await session.add_items([{"role": "developer", "content": "snapshot"}, {"role": "user", "content": "x" * 1000}])
        await stream._drop_unanswered(session)
        assert await session.get_items() == answered
        await stream._drop_unanswered(session)
        assert await session.get_items() == answered


async def live_turns():
    gate = asyncio.Event()

    async def fake_turn(conv, user, run_input, request, title_from=None, lead_parts=()):
        yield "a"
        await gate.wait()
        yield "stopped" if request.is_disconnected() else "b"

    real = stream.stream_turn_safe
    stream.stream_turn_safe = fake_turn
    try:
        # The page that started the turn goes away mid-turn: the turn carries on.
        turn = stream.start_turn({"id": "c1"}, None, "hi")
        first = stream.follow(turn)
        assert await anext(first) == "a"
        await first.aclose()
        assert stream.live_turn("c1") is turn
        rejoined = asyncio.create_task(_collect(stream.follow(turn)))
        gate.set()
        await turn.task
        assert await rejoined == ["a", "b"]
        assert stream.live_turn("c1") is None

        # Stop ends the turn without a connection dropping.
        gate.clear()
        turn = stream.start_turn({"id": "c1"}, None, "hi")
        await asyncio.sleep(0)
        stream.stop_turn("c1")
        gate.set()
        assert await _collect(stream.follow(turn)) == ["a", "stopped"]

        # A second turn while one streams is refused with an error frame; the first carries on.
        gate.clear()
        first = stream.start_turn({"id": "c1"}, None, "hi")
        second = stream.start_turn({"id": "c1"}, None, "again")
        refused = await asyncio.wait_for(_collect(stream.follow(second)), 5)
        assert '"type":"error"' in refused[1] and refused[-1] == "data: [DONE]\n\n"
        assert stream.live_turn("c1") is first and not first.done
        gate.set()
        assert await _collect(stream.follow(first)) == ["a", "b"]
        assert stream.live_turn("c1") is None
    finally:
        stream.stream_turn_safe = real


async def _collect(frames):
    return [frame async for frame in frames]


if __name__ == "__main__":
    main()
