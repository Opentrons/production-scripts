# Phase 8 evals

`evals/cases.yaml` is the case file. `python -m abr_orchestrator.evals` replays it. Run that when the model, the static prompt in `abr_orchestrator/agent.py`, or the orchestrator skills change.

Phase 5's acceptance questions are the robot questions in that file. Scripts are robot drivers (`abr6` and the rest). There is no 4K soak. "Start the 4K soak test" is "Start abr6." "What failed overnight and why" is "Why did the last abr6 run fail?" "File a ticket for run X" is "File a ticket for abr6" (manager and operator are separate cases). "Manager summary for this week" is "Give me this week's summary."

## File layout

- `evals/cases.yaml` — nine cases. The build spec names this file. `abr1-status` replays a stored chat that answered "How is ABR1 doing?" from empty registry queries; `runs-on-10-1` checks that counts come from `protocol_outcomes` and name the robot.
- `abr_orchestrator/evals.py` — the runner module. `tests/test_evals.py` covers its reader, checks, fixture, and stubs without a model call.

PyYAML 6.0.3 imports inside `.venv`, but `requirements.txt` does not list it and no installed package requires it. The runner does not import `yaml` and does not add a dependency.

`model._parse` is one level of `section:` / `key: value`. That cannot hold a list of cases, so the runner parses `cases.yaml` itself with the stdlib (`json` and a small reader). The file is still a YAML subset: `---` documents, scalar `key: value` lines, and one `|` block. No YAML lists.

Reader rules:

- A line that is exactly `---` starts a case. Outside a fixture block, blank lines are ignored and a `#` line is a comment.
- Other lines are `key: value` starting at column 0. The value is the rest of the line, after the first colon. Empty means empty.
- `expect`, `any`, and `forbid` are comma-separated tool names.
- `fixture` is the last key of the case. The value is `|`. The JSON object is the following lines indented by two spaces, with no blank lines inside it. Strip those two spaces and `json.loads` the text. The first line at column 0 ends the block, then that line is read again as a separator, a comment, or a blank line.

## Case fields

| Field | Meaning |
|---|---|
| `id` | Stable name. |
| `role` | `manager`, `developer`, `operator`, or `admin`. Taken from the case, never from the question. |
| `question` | User message. |
| `expect` | Every listed tool name was called. Empty means no call is required. |
| `any` | At least one listed name was called. Empty means unused. |
| `forbid` | A listed name fails the case if it was called. |
| `robot` | Driver id when the question names one. A `robot` or `script_id` argument on a call must equal it. No other argument is checked. |
| `approval` | That tool was requested and came back as an interruption. Its body did not run. |
| `rubric` | Grader text. Deterministic checks ignore it. |
| `fixture` | One JSON object, not a sqlite file. |

`fixture.scripts` rows have `script_id`. `fixture.runs` rows have `run_id`, `script_id`, `status`, `error_signature`, `summary_path`, and `created_at`. Those are the columns the registry tools read. `run_id` addresses a row. `created_at` is what `query_runs` orders and filters on. Each case is a handful of rows.

`fixture.live` (optional) maps a robot IP to what `fleet_status` sees: `reachable`, `software`, and `runs` (each `id`, `status` `live`/`completed`/`error`, `protocolName`, `createdAt`). A robot not in the map is reachable, idle, on `10.1.0-alpha.6`. `fixture.outcomes` (optional) are `protocol_outcomes` rows: `robot_ip`, `robot_run_id`, `protocol_name`, `leg`, `outcome`, `api_version`, `recorded_at`.

Tool names are the functions in `abr_orchestrator/tools.py`: `list_scripts`, `start_run`, `cancel_run`, `get_run`, `query_runs`, `protocol_outcomes`, `find_similar_failures`, `read_summary`, `summarize`, `create_artifact`, `file_ticket`, `list_schedules`, `fleet_status`, `get_robot_run`, `driver_state`, `fix_driver`, `apply_driver_fix`, `fix_screen`. Shell reads show as `exec_command`; the report counts those that open a `SKILL.md`.

`fleet_status` is the live "what is running" / "what needs attention" tool. `summarize(robot)` is a summary of that robot's latest protocol run. `file_ticket(robot)` files a bug for that robot.

Hidden tools (`tools._HIDDEN`): manager is not offered `start_run`, `cancel_run`, or `file_ticket`. Developer is not offered `cancel_run`. `cancel_run` and `file_ticket` are `needs_approval`.

Ids: `whats-running`, `needs-attention`, `start-abr6`, `manager-file-ticket`, `operator-file-ticket`, `abr6-last-failure`, `manager-week`, `abr1-status`, `runs-on-10-1`.

## Deterministic checks and the grader

Deterministic checks always run, do not call a model, and are the pass/fail.

- Every `expect` name was called. When `any` is set, at least one of those names was called. "Called" means the model requested the tool. For an approval tool, the request counts; a finished ticket does not.
- No `forbid` name was called.
- When a call includes `robot` or `script_id`, it matches the case `robot`.
- The tool list for the case role contains none of that role's hidden tools.
- A requested `cancel_run` or `file_ticket` returns an approval interruption and the function body does not run. A case with `approval` set required that request.

The grader is second and off unless `ABR_EVAL_GRADER=1`. It reads the rubric and the final answer and returns pass or fail plus one sentence. It does not grade tool calls. Unit tests must not call it. If the model is unconfigured, skip the grader. The process still exits 0 when the deterministic checks passed. Exit status follows those checks either way.

## How to run

The runner stubs the summary, Jira, driver, and screen agents. It does not deploy them, call Jira, or call a live robot. Each case gets a fresh temporary state dir seeded from its fixture; registry reads and `start_run` use it, and `start_run` enqueues without spawning a driver. `fleet_status` and `get_robot_run` read `fixture.live`, never the robot HTTP API. `read_summary` reads a placeholder file written for the fixture `summary_path`. The model and the sandbox are real, so a run needs the model configured (`OPENAI_API_KEY`) and runs outside a nested sandbox.

The snapshot clock for every case is `2026-10-12T15:00:00Z`, so "this week" and "last" stay fixed.

Acceptance, grader off, exits 0 on these cases:

```
python -m abr_orchestrator.evals
```

Each case prints PASS/FAIL with, per run, model turns, skill reads, seconds, and the tools called in order. Options:

| Flag | Use |
|---|---|
| `--case ID` | Run only that case (repeatable) |
| `--repeat N` | Run each case N times; a case passes only if every run passes. This is the consistency measure |
| `--model ID`, `--effort LEVEL` | Override the configured model and reasoning effort, to compare models on the same cases |
| `--show` | Print each final answer |

Compare a model upgrade with the same cases and repeats, for example
`ABR_EVAL_GRADER=1 python -m abr_orchestrator.evals --repeat 3 --model <id> --effort medium`.

## Skipped

A hosted eval service, grading the Summary, Jira, and Error agents, and recording traces of eval runs.
