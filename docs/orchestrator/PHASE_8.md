# Phase 8 — Observability and evals

Specified, not implemented. The four-line phase in `docs/ABR_ORCHESTRATOR_BUILD_SPEC.md` §12 points here.

| Piece | Spec | Later code | Acceptance |
|---|---|---|---|
| Tracing | [phase8/tracing.md](phase8/tracing.md) | `abr_orchestrator/tracing.py`, hooked from `configure_model` | `tests/test_tracing.py` |
| Metrics | [phase8/metrics.md](phase8/metrics.md) | `abr_orchestrator.metrics.daily(state_dir, day)` | temp registry: abr6 failure rate 1/3, throughput 3 |
| Evals | [phase8/evals.md](phase8/evals.md) | `python -m abr_orchestrator.evals` | grader off, exits 0 on [evals/cases.yaml](../../evals/cases.yaml) |

Build tracing first. `daily` sums the JSONL that processor writes. Evals do not read traces.

Nothing new is added: no database, no dependency, no OpenTelemetry, no dashboard. Cost uses `logs/token_count.py`. Approval rate, turns, throughput, and failure rate are queries on `orchestrator.db` and `registry.db`.

The grader stays off unless `ABR_EVAL_GRADER=1`. Deterministic checks are the pass/fail. Summary, Jira, and Error agents are not graded.
