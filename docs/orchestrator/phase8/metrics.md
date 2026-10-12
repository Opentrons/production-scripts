# Phase 8 metrics

One later function. Do not add a module, table, database, or dependency for this spec.

```python
abr_orchestrator.metrics.daily(state_dir, day) -> dict
```

`day` is `YYYY-MM-DD` (UTC). `state_dir` is the existing ABR state directory (`registry.db`, `orchestrator.db`, `traces/`). Open a database only when that file already exists. A missing file yields the empty values below. Do not call `init` and do not `CREATE TABLE`.

Day match for every app timestamp: `substr(column, 1, 10) = day`. Those timestamps are `datetime.now(timezone.utc).isoformat()` (`2026-10-12T…+00:00`). Same bucket as `runner.metric_trend`.

## Sources

| Metric | Read |
| --- | --- |
| Tokens, cost, tool-call counts | `state_dir/traces/{day}.jsonl` only |
| Approval rate | `orchestrator.db` `approvals` |
| Average turns | `orchestrator.db` `conversations` + `ui_turns` |
| Throughput, failure rate | `registry.db` `runs` |

`agents_catalog.catalog` already fills `counts_24h` from `agent_invocations.started_at` over a rolling 24 hours, bucketed by `status`, plus `total`. That is not a calendar day and not a tool-call count. `daily` does not call it.

`run_metrics` is the ABR playback extractor. Leave it alone.

## Trace lines

The Phase 8 processor writes one JSON object per line to `state_dir/traces/YYYY-MM-DD.jsonl` (production: `/var/lib/abr/traces/YYYY-MM-DD.jsonl`). `daily` reads that file and ignores every other field.

```json
{"usage": {"input_tokens": 0, "output_tokens": 0}, "tool_calls": ["tool_name"]}
```

- `usage.input_tokens` and `usage.output_tokens` match `logs/token_count.py` (`usage.input_tokens`, `usage.output_tokens`). Sum them. Missing `usage` or a missing count is 0.
- `tool_calls` is a list of tool names. The count is the length of the list. Missing `tool_calls` is 0. An `output` field may be on the line; `daily` does not read it.
- Skip blank lines and lines that are not a JSON object.
- Missing file: input 0, output 0, cost 0, tool_calls 0.

## Cost

Load `INPUT_PRICE_PER_M` and `OUTPUT_PRICE_PER_M` from `logs/token_count.py`. That file is a script (`logs/` has no `__init__.py`); load it with `importlib.util`. Do not copy the numbers into another table.

```text
cost = (input_tokens / 1_000_000) * INPUT_PRICE_PER_M
     + (output_tokens / 1_000_000) * OUTPUT_PRICE_PER_M
```

That is `calculate_cost` without the prints. Current constants are `6.00` and `24.00`.

## Approval rate

`approvals.status` has no CHECK. The strings the code writes are `pending`, `approved`, `denied`, and `expired`.

- `save_pending` inserts `pending` and leaves `decided_at` null.
- `decide` sets `approved` or `denied`, and sets `decided_by` and `decided_at`.
- `record_auto_approval` inserts `approved` with `decided_at` set. It does not write `audit`.
- `expire_unrestorable` sets `expired` and does not set `decided_at`.

```text
approved = status = 'approved' AND substr(decided_at, 1, 10) = day
denied   = status = 'denied'   AND substr(decided_at, 1, 10) = day
approval_rate = approved / (approved + denied)
```

`pending` and `expired` stay out. Date by `decided_at`, not `created_at` and not `audit.ts`. Denominator 0 → `null`.

## Average turns

Use `ui_turns`. An assistant answer is one row: `append_turn` inserts `role='assistant'` with `created_at` set. `save_user_message` inserts `role='user'`. Both timestamps can be dated.

`agent_messages` (SDK `SQLiteSession` default, same `orchestrator.db`) also has `created_at` (`DEFAULT CURRENT_TIMESTAMP`), but `role` is inside `message_data`, not a column, and one answer is many SDK items. Do not count it. The headless `messages` table is a different pool. Do not count it.

```text
updated = conversations where substr(updated_at, 1, 10) = day
turns   = ui_turns where role = 'assistant'
          AND substr(created_at, 1, 10) = day
          AND conversation_id IN updated
avg_turns = turns / updated
```

`updated` empty → `null`. A conversation touched that day with no assistant row that day adds 0 to `turns` and 1 to `updated`.

## Runner throughput and failure rate

`runs.status` CHECK in `abr_runner/migrations/001_init.sql`:

```text
queued, running, succeeded, failed, timed_out, cancelled, crashed
```

Terminal statuses are `succeeded`, `failed`, `timed_out`, `cancelled`, `crashed`. A finished run is a terminal row whose `finished_at` is set. `_finish` writes that pair only while the row is `running`, and writes a `run_events` row of type `finished`. `request_cancel` on a `queued` row sets `cancelled` and `finished_at` itself. Count `runs` rows, not `run_events`.

Bucket by `finished_at`. `queued` and `running` have no `finished_at` and are out.

```text
throughput = count of terminal runs with substr(finished_at, 1, 10) = day
```

One number for the day, every script.

Per `script_id`, among that day's finished runs:

```text
failures    = status IN ('failed', 'timed_out', 'crashed')
failure_rate = failures / finished
```

`cancelled` is finished and is only in the denominator. A script with no finished run that day is absent. `started_at` is not the bucket.

## Return value

```python
{
    "day": "2026-10-12",
    "tokens": {"input": 1000000, "output": 1000000},
    "cost": 30.0,
    "tool_calls": 2,
    "approval_rate": None,
    "avg_turns": None,
    "throughput": 3,
    "failure_rate": {"abr6": 1 / 3},
}
```

`cost` is a float. `approval_rate` and `avg_turns` are float or `None`. `failure_rate` maps `script_id` to a float. Empty inputs: tokens `{input: 0, output: 0}`, `cost` 0, `tool_calls` 0, rates `None`, `throughput` 0, `failure_rate` `{}`.

The example is the acceptance case below, with no approvals and no chats, and the prices at `6.00` / `24.00`.

## Acceptance

Temp `state_dir`. No live model.

1. Insert script `abr6` (`runs.script_id` references `scripts`). Insert three runs with `finished_at` on `day`: two `succeeded`, one `failed`.
2. Write `traces/{day}.jsonl` with two lines:

```json
{"usage": {"input_tokens": 1000000, "output_tokens": 0}, "tool_calls": ["list_runs"]}
{"usage": {"input_tokens": 0, "output_tokens": 1000000}, "tool_calls": ["get_run"]}
```

3. `daily(state_dir, day)` returns `throughput == 3`, `failure_rate["abr6"] == 1/3`, `tokens == {"input": 1000000, "output": 1000000}`, `tool_calls == 2`, and `cost == INPUT_PRICE_PER_M + OUTPUT_PRICE_PER_M`.

## Skipped

Dashboards, Prometheus, per-model price lists, historical backfill.
