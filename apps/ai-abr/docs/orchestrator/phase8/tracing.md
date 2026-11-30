# Phase 8 tracing

One later module, `abr_orchestrator/tracing.py`. Do not add it in this spec. No new dependencies.

`JsonlProcessor(TracingProcessor)` appends one JSON object per finished span. `on_trace_start`, `on_trace_end`, `on_span_start`, `shutdown`, and `force_flush` are empty. `on_span_end` catches `Exception` and returns. Read attributes off the span. Do not call `span.export()` (`NoOpSpan.export` is `None`).

## Hook

`configure_model` in `abr_orchestrator/model.py`. Replace `set_tracing_disabled(True)`.

`set_tracing_disabled(True)` makes `DefaultTraceProvider.create_span` return `NoOpSpan`. `NoOpSpan.finish` never calls `on_span_end`, so a local processor would write nothing.

Export to OpenAI is a different switch. The default processor is `BatchTraceProcessor(BackendSpanExporter)`, endpoint `https://api.openai.com/v1/traces/ingest`, registered by `get_trace_provider()`. It sends `OPENAI_API_KEY`. `set_default_openai_client(..., use_for_tracing=False)` only skips `set_tracing_export_api_key`. Leave that call. It does not stop the POST.

Two calls, in this order, every time `configure_model` runs:

```python
from agents import set_trace_processors, set_tracing_disabled
from agents.tracing.processors import default_processor

set_tracing_disabled(False)
set_trace_processors(
    [default_processor(), processor] if cfg.export_to_openai else [processor]
)
```

`export_to_openai` false: the list is only `JsonlProcessor`, so nothing is posted to `api.openai.com`. `export_to_openai` true: the default exporter stays and the local processor is added beside it. `set_trace_processors` replaces the list, so a second `configure_model` does not stack processors. Do not set `RunConfig.tracing_disabled`.

## Directory

```python
def traces_dir(cfg) -> Path:
    if cfg.local_dir and cfg.local_dir != "/var/lib/abr/traces":
        return Path(cfg.local_dir)
    return _state() / "traces"  # abr_runner.runner._state
```

`Config.local_dir` defaults to `/var/lib/abr/traces` even when the yaml omits the key. That string is not an override. Any other `local_dir` is the traces directory. Otherwise `<ABR_STATE_DIR or ~/.local/share/abr>/traces`. On the Pi, `ABR_STATE_DIR=/var/lib/abr`, so the default file is still `/var/lib/abr/traces/YYYY-MM-DD.jsonl`.

`path.parent.mkdir(parents=True, exist_ok=True)`, then `path.open("a", encoding="utf-8")` and one line plus `\n`. No queue, no thread, no other rotation.

Filename date is the local date of `span.ended_at` (`datetime.fromisoformat(ended_at).astimezone().date()`). The SDK writes that timestamp as UTC ISO-8601 (`datetime.now(timezone.utc).isoformat()`). Missing `ended_at`: do not write.

## Record

One object. Same keys on every line. `null` where noted.

| Key | Type | SDK field |
| --- | --- | --- |
| `trace_id` | str | `span.trace_id` |
| `span_id` | str | `span.span_id` |
| `parent_id` | str or null | `span.parent_id` |
| `type` | str | `span.span_data.type` |
| `agent` | str | `span.span_data.name` when `type == "agent"`; `span.span_data.agent_name` when `type == "turn"`; else `""` |
| `tool_calls` | list of str | `[span.span_data.name]` when `type == "function"`; else `[]` |
| `output` | str or null | `span.span_data.output` when `type == "function"` and not `None`; else `null` |
| `usage` | object or null | `span.span_data.usage` when `type` is `response` or `generation` and that value is a dict; else `null` |
| `latency_s` | float or null | `ended_at` minus `started_at`, seconds. Either missing: `null` |
| `user_id` | str | `span.trace_metadata["user_id"]` when that value is a str; else `""` |

`usage` on the line is only `{"input_tokens": int, "output_tokens": int}` (missing count is 0). Those ints are what `model_usage_to_span_usage` stores on a response span (`span_data.usage`). This process uses the Responses API, so model calls are `response` spans, not `generation` spans. Do not copy `task` or `turn` usage: `attach_usage_to_span` puts aggregates there, and `metrics.daily` sums every line.

`tool_calls` is the function name of this span, not `AgentSpanData.tools` (those are available tools). A function span has no agent name; `parent_id` points at the turn span, which has `agent_name`. Do not keep a parent map.

`user_id` is not on the span by itself. The run already passes `OrchestratorContext` as Runner `context`. The SDK copies `RunConfig.trace_metadata` onto the trace, and the processor reads `span.trace_metadata["user_id"]`. Do not add a context type and do not change `Runner.run`'s signature.

Set that dict on the two existing `RunConfig(...)` calls:

- `abr_orchestrator/stream.py` — `trace_metadata={"user_id": user.id}`
- `abr_orchestrator/cli.py` `_live` — `trace_metadata={"user_id": user_id}`

`titles.py` stays unset (`user_id` `""`). A missing key stays `""`.

`metrics.daily` reads `usage.input_tokens`, `usage.output_tokens`, and `tool_calls`, and ignores every other field. `usage: null` counts as zeros.

## Redaction

Import `_SECRET` from `abr_orchestrator.stream`. Do not copy it and do not scan env values (`_redact` does; this does not).

```python
_SECRET = re.compile(r"(?i)(api[_-]?key|token|secret|password|authorization)(\s*[:=]\s*)\S+")
# stream.py replaces with \1\2[redacted]
```

For a function output: `str(output)`, run `_SECRET.sub(r"\1\2[redacted]", text)`, then `text[:500]`. The regex misses JSON quotes (`"api_key": "..."`). Tool results here are strings. Do not add a second scanner.

## Test

`tests/test_tracing.py`. Do not write it here. No live model. Construct `JsonlProcessor(tmp_path / "traces")` and call `on_span_end` with a fake span (a namespace is enough):

- `span_data.type == "function"`, `span_data.name == "fleet_status"`
- `span_data.output == "api_key: supersecret " + ("x" * 800)`
- `ended_at` set to an aware ISO timestamp, `started_at` one second earlier
- `trace_metadata` is `None`

Asserts:

- exactly one file, `tmp_path / "traces" / "{local date of ended_at}.jsonl"`
- exactly one line, `json.loads` is one object
- `"supersecret"` is not in the line; `output` contains `"[redacted]"`
- `len(output) <= 500`
- `tool_calls == ["fleet_status"]`

## Skipped

OpenTelemetry, sampling, and a trace database. OTel stays out until someone asks.
