# Frontend gaps — verified against openai-agents 0.21.1

Checked `.venv` (`agents` 0.21.1) before writing the orchestrator tool, sandbox, and activity changes. Where this file and `BACKEND_CHANGES.md` disagree, the installed package or the existing tests won.

## SDK facts

### function_tool context

`agents/tool.py` `function_tool` docstring: if the function takes `RunContextWrapper` as the first argument, it must match the agent's context type.

`agents/function_schema.py` sets `takes_context` when the first parameter's origin is `RunContextWrapper` or `ToolContext`. `RunContextWrapper[OrchestratorContext]` counts (`get_origin` is `RunContextWrapper`). That parameter is removed from the JSON schema. The model does not see `ctx`.

Invocation (`agents/tool.py`, the `_on_invoke_tool` closure): an async tool is awaited on the running loop. A sync tool is `asyncio.to_thread(...)`. The object passed in is a `ToolContext`, which subclasses `RunContextWrapper`, so `ctx.context` is the object passed to `Runner.run(..., context=...)`.

### Sync tools and the event loop

Sync function tools do **not** run on the loop thread. They run in a worker via `asyncio.to_thread`. `asyncio.run` inside a sync tool would not hit "cannot be called from a running event loop" today, but it would hold a thread for the whole sub-agent run. `summarize`, `file_ticket`, `start_run`, and `cancel_run` are async and awaited on the loop anyway.

### Sandbox shutdown

`UnixLocalSandboxClient.create()` returns `SandboxSession` (`agents/sandbox/session/sandbox_session.py`), wrapping `UnixLocalSandboxSession`.

| Method | What 0.21.1 actually does |
|---|---|
| `stop()` | Persistence only. Snapshots the workspace. Does not tear the session down. |
| `shutdown()` | Backend teardown. Unix local's `_shutdown_backend` is a no-op; `_after_shutdown` sets `_running = False`. |
| `aclose()` | The cleanup entry point outside `async with`: pre-stop hooks, `stop()`, `shutdown()`, then session dependencies. |
| `__aexit__` | Calls `aclose()`. |

`UnixLocalSandboxClient.delete()` removes the on-disk workspace only when `workspace_root_owned` is true. The orchestrator passes a scratch root, so that flag is false and `delete()` would not remove it.

`abr_orchestrator.sandbox.stop_session(session)` calls `aclose()` and swallows `Exception`, so a second call (persist fails once the session is already stopped) does not raise. `CancelledError` is not swallowed.

## Adaptations

### Snapshot cache is 5 seconds, invalidated by the db file

`BACKEND_CHANGES.md` §7.3 says cache registry reads for 5 seconds. A pure TTL would keep `queue_depth` / `running` / `failures` stale for 5 seconds after another process writes `registry.db`. `tests/test_orchestrator.py` updates a run and expects the next snapshot to see it immediately.

`_registry()` reuses the last read for 5 seconds only when `registry.db` and `registry.db-wal` are unchanged (`mtime_ns` and size). A write is visible on the next instructions build. An unchanged database is not queried again during a 20-turn answer. `time` in the snapshot is not cached.

### `_who` still accepts a dict or a namespace

The live path reads `OrchestratorContext` off `ctx.context` (`user_id`, `role`). `tests/test_orchestrator.py` calls `instructions` with a dict and a `SimpleNamespace`. Those still override the prompt. A missing context falls back to the `user_id` and `role` passed into `orchestrator()`.

### Path keys

`_snapshot` paths, last, absolute:

- `logs_dir` — `<repo>/sandbox/logs/latest`
- `summaries_dir` — `<repo>/sandbox/summaries`
- `runs_dir` — `<state>/runs`
- `context_dir` — `<repo>/abr_orchestrator/context` (the skill directory, not `context.py`)

`STATIC` no longer says to open skill-context first. It tells the model to open `.agents/abr-orchestrator-skills/orchestrator-router/SKILL.md`.

`tests/test_orchestrator.py` still asserts the old STATIC line and the old path keys (`logs`, `summaries`, `runs`, `context`). That test file was not part of this change. Those two assertions will fail until that test is updated. Do not point the keys back at `sandbox/logs` without `latest`.

### Shared artifacts

`agent/artifact_lock.py` locks `sandbox/.artifacts.lock` around collect-and-run in the summary, Jira, and error agents. One lock for every robot. Split `sandbox/logs` per robot when overlapping runs make the wait matter.

### Jira notes

`run_jira` still drops `notes`. `jira_agent` has no notes argument.

### Hook agent name

The runner still inserts `agent = "error_jira"` for the Jira hook. `tests/test_abr_runner.py` asserts that name. Normalize to `jira` in the catalog, not in the hook.

### Model constant

`agent.agent_runner.MODEL` is still `"openai.gpt-5.6-terra"`. Nothing else imported it. Call sites use `AGENT_MODEL = "openai.gpt-5.6-luna"`. The catalog should import `AGENT_MODEL`.

### `orchestrator()` no longer inits the runner

`abr_runner.init` and the scratch/runs/logs `mkdir` were removed from `orchestrator()`. The ASGI lifespan in `api.py` already does both. `cli.serve` calls `init`. `cli._live` (`abr ask` / `abr chat`) does not, and it does not pass `context=` or stop the sandbox. A question on a fresh state dir will fail in the snapshot until something has called `init`.

## What the API agent should call

```text
OrchestratorContext(user_id, role, conversation_id)
    abr_orchestrator.context

orchestrator(user_id, role) -> SandboxAgent
    Does not init the DB and does not mkdir.
    Runner.run / run_streamed must receive context=OrchestratorContext(...).
    Mutating tools raise RuntimeError("missing OrchestratorContext") otherwise.

await stop_session(session) -> None
    abr_orchestrator.sandbox. Never raises on a second call.

await run_summary(robot_ip, protocol_name=None, *, trigger=None) -> str
await run_jira(robot_ip, notes="", *, trigger=None) -> str
run_summary_sync(...) / run_jira_sync(...)
    abr_orchestrator.adapters. notes is accepted and ignored.
    Pass trigger="orchestrator:<user_id>" from the chat tools (they already do).

tools: async start_run, cancel_run, summarize, file_ticket
    First parameter is RunContextWrapper[OrchestratorContext].
    requested_by is "<user_id> (<role>)".
    cancel_run stores "<user_id> (<role>): <reason>".
    set_role and the role ContextVar are gone. tools_for(role) still hides tools.
    Audit calls abr_orchestrator.store.audit(context, action, target, result)
    when that module exists. ImportError or a raising audit is ignored.
    Actions: start_run, cancel_request, file_ticket.

start_invocation(agent, trigger=None, robot_ip="") -> int | None
finish_invocation(row_id, ok, output_ref=None) -> None
note_detail(row_id, line) -> None
async with recorded(agent, robot_ip="", trigger=None) as holder
    agent.activity. holder is None when skipped, else
    {"output_ref", "chat_id", "id"}.
    Skips the insert when trigger (or ABR_AGENT_TRIGGER) is "post_run_hook",
    or when ABR_STATE_DIR / registry.db / the new columns are missing.
    Links ABR_RUN_ID. Writes robot_ip and pid.
    Chat turns: start_invocation("orchestrator", f"user:{user_id}") and
    finish_invocation(row_id, ok).

AGENT_MODEL
    agent.agent_runner. "openai.gpt-5.6-luna".
```

`abr_runner.init` applies every `migrations/NNN_*.sql` whose version is not already in `schema_version`. `001` does not insert its own row; `init` inserts `1` if the script did not. `002` adds `robot_ip`, `chat_id`, `pid`, `detail`, the status index, and inserts version `2`. `init` does not insert that version again. A database already at version 1 gets the columns on the next `init`.

`recover()` marks `agent_invocations` rows with `status='started'` and a positive `pid` as `failed` / `output_ref='process ended'` when `os.kill(pid, 0)` fails. A null pid is left alone (hook rows). A missing table or column is ignored.

## Stream and store

Checked `openai-agents` 0.21.1 in `.venv` (`agents` 0.21.1, `openai` 3.2.0) before using these classes. `import abr_orchestrator.stream` does not import the agent or the model.

### RunState

`RunState.to_json(self, *, context_serializer=None, strict_context=False, include_tracing_api_key=False) -> dict`. It returns a dict, not a string. `to_string` returns `str`.

`RunState.from_json(initial_agent, state_json, *, context_override=None, context_deserializer=None, strict_context=False)` is **async** and needs the agent that owns the run. `load_pending` returns `(parsed_dict_or_None, row)`. It does not rebuild a `RunState`. `stream_turn` awaits `RunState.from_json(agent, state_json, context_override={user_id, role, conversation_id})`, then `approve` / `reject`, then `store.decide` (audit only, no model call). If `to_json` raises, `state_blob` is NULL.

Chat resume is the tuple `("approval", {approvalId, approved})` that `api.py` already passes as `run_input`. A rejection emits `tool-output-denied` for that `tool_call_id` before `Runner.run_streamed`.

### SQLiteSession

`SQLiteSession(session_id, db_path=':memory:', sessions_table='agent_sessions', messages_table='agent_messages', session_settings=None)`. `sdk_session(state_dir, conversation_id)` is `SQLiteSession(conversation_id, orchestrator.db)` with the default table names, in the same file as conversations and approvals.

### Stream events (0.21.1)

`agents/stream_events.py`:

| Class | `type` | Fields used |
|---|---|---|
| `RawResponsesStreamEvent` | `raw_response_event` | `data` (a Responses stream event) |
| `RunItemStreamEvent` | `run_item_stream_event` | `name`, `item` |
| `AgentUpdatedStreamEvent` | `agent_updated_stream_event` | `new_agent` (no name on the event itself) |

`name` includes `tool_called` and `tool_output`. There is no denial name. `ToolApprovalItem` (`agents/items.py`) has `.call_id`, `.name` / `.tool_name`, and `.arguments` (a string). `ToolCallItem.call_id` prefers `raw_item.call_id` then `raw_item.id`. `ToolCallOutputItem.output` is the Python return value; `raw_item` is often a dict with `call_id` and `output`.

Responses event `type` strings match the §4.2 table. The classes are `ResponseTextDeltaEvent` (`response.output_text.delta`: `delta`, `item_id`), `ResponseTextDoneEvent` (`response.output_text.done`), `ResponseFunctionCallArgumentsDeltaEvent` (`item_id`, `delta`), `ResponseOutputItemAddedEvent` (`item`), `ResponseCreatedEvent`, `ResponseCompletedEvent`, `ResponseReasoningSummaryTextDeltaEvent` (`delta`, `item_id`).

`ResponseFunctionToolCall` fields: `arguments` (str), `call_id`, `name`, `type` (`function_call`), `id`, `caller`, `namespace`, `status` (`in_progress` | `completed` | `incomplete`).

Tool failure is not a separate stream event. `default_tool_error_function` returns a string that starts with `An error occurred while running the tool.` Function-call output `status` is not `failed`. `translate` emits `tool-output-error` when `item.error` is set, `raw_item.status == "failed"` (the SDK uses that on apply_patch rejection), or the output is that default error string. Unknown event types are remembered and ignored.

`RunResultStreaming.cancel("immediate")` sets `is_complete = True`. After a disconnect cancel, `stream_turn_safe` does not cancel a second time. `stop_session` (`aclose`) still runs. `MaxTurnsExceeded` is `agents.exceptions.MaxTurnsExceeded`. The stream emits `data-turn-limit`, then `text-end` / `reasoning-end` for anything still open, then `finish` and `data: [DONE]`.

Pings are `: ping\n\n` after 15 seconds without an SDK event. Disconnect is checked about once a second so it is not stuck behind that timeout. §4.3 sub-agent progress is not polled; `activity.note_detail` is the hook for that later.

### Store versus the docs

`BACKEND_CHANGES` omits `state_dir` on store calls. `api.py` passes it, and so does this module. `pending_for(state_dir, user, status="pending")` returns `{count, ids, items}`.

Conversations use `ui_turns` (§5), not product.md §8.4's `ui_messages`. Users are rows in the `users` table of `orchestrator.db`, created by registering in the UI (`POST /api/users`).

Session rows store the sha256 hex of the cookie value, not the raw token. `user_for_session` hashes before lookup. Expiry is 8 hours. `drop_session` deletes that digest.

`expire_unrestorable` expires pending rows with a NULL `state_blob` except `cancel_run`. `api.py` treats a null blob on `cancel_run` as "call `request_cancel`"; those rows stay pending across a restart. A model approval that failed to serialize still expires.

`activity.start_invocation` records only when `ABR_STATE_DIR` is set and `registry.db` exists (and the §8.1 columns are present). The stream store uses `runner._state()`, which falls back to `~/.local/share/abr` when that env var is unset. Chat turns call `start_invocation("orchestrator", "user:<id>")` and `finish_invocation(row_id, ok)` with `ok` true when a `RunResultStreaming` was created.

### Fleet, robots, catalog

`error_jira` stays the hook's DB value (see above). The catalog and `invocations` report it as `jira`.

`AGENT_MODEL` in `agent.agent_runner` is `"openai.gpt-5.6-luna"`. The catalog imports it. If the attribute is missing, the same string is used and `model_note` says so. The orchestrator model is `load_config().model_id`, or `"unconfigured"` when that raises. The error agent is "Not connected to the loop". The protocol agent is "Turned off". A `started` row whose pid is dead is shown as "Stopped unexpectedly" and is not written here.

`openapi.json` was not fetched. No robot was reachable from this environment. `tests/fixtures/robot_runs/runs.json` uses the field names from product.md §8.2 and `logs/artifact_cache.py`: `data[].id`, `status`, `protocolId`, `createdAt`, `startedAt`, `completedAt`, `errors`, `hasEverEnteredErrorRecovery`, plus `warnings` for the recovered well. Protocol names are read from `GET /protocols/{id}` `data.metadata.protocolName` when a poll succeeds. Names are cached for the life of the process.

Stdout markers are scanned in 64KB chunks, 8MB cap, 1KB overlap so a ticket or summary line is not split. Fleet `tickets_7d` looks at the newest 100 runs per driver. Log tails read at most 1MB. A driver belongs to the robot with its name, or else the robot with its IP.

## Frontend

The lab UI lives in `web/` and talks to the API above. It follows `product.md` and `design.md` with these adaptations:

- The fleet count is the number of physical robots the API returns (14, one row per robot in `ROBOTS`). The ticket column stays "Tickets, 7 days" because `GET /api/fleet` only sends `tickets_7d`.
- shadcn 4.21.4 (`radix-nova`), AI Elements 1.9.0, and Dice UI `status` are copied into `web/src/components`. The well plate is the only custom piece. Copied sources are restyled to the design tokens (Instrument Sans, liquid status colors, 6px controls, 12px chat and approval surfaces). Syntax highlighting loads only when a message contains a code fence.
- With no valid session cookie every `/api` route except `/api/health`, `/api/users` and `/api/session` returns 401, and the robot WebSockets close with 4401. The UI then shows its login and registration form. New accounts get `ABR_DEFAULT_ROLE` (default `operator`).
