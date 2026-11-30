# Orchestrator skills — integration

New skills live in `sandbox/skills/abr-orchestrator-skills/`, following the same
nested-group layout as `opentrons-flex-skills/` and `jira-mcp-skills/`
(a group `README.md`, then `<skill>/SKILL.md` with optional `references/`).
`skill-context/SKILL.md` gains one catalog section, one decision-shortcut row,
and one anti-pattern so every other agent SKIPs the folder.

The orchestrator already mounts `sandbox/skills/` through
`Skills(from_=LocalDir(...))`, so the files are visible at
`.agents/abr-orchestrator-skills/` with no code change. Four small changes make
the skills work as written.

## 1. Point the orchestrator at its router (`abr_orchestrator/agent.py`)

The orchestrator's `STATIC` instructions never mention skills, and
`skill-context` tells every agent to open it first. Add the entry rule, the
same way the other agents' prompts name `.agents/skill-context/SKILL.md`:

```python
STATIC = "\n".join(
    (
        "You operate and explain the ABR test system on this Pi.",
        "Skills are mounted under `.agents/`. Before any other skill, open "
        "`.agents/abr-orchestrator-skills/orchestrator-router/SKILL.md` and follow it. "
        "Do not open `skill-context` first; your router replaces it.",
        # ... existing lines unchanged ...
    )
)
```

## 2. Put absolute paths in the snapshot (`_snapshot` in `agent.py`)

The sandbox root is scratch. Logs, runs, and context are read-only grants at
absolute host paths the model cannot guess. The skills fall back to the run
record's `workdir`, but a `paths:` block is cheaper and works before any
`get_run` call:

```python
def _snapshot(user_id: str, role: str) -> str:
    ...
    repo, state = _repo(), _state()
    paths = (
        f"paths:\n"
        f"  logs_dir: {(repo / 'sandbox' / 'logs' / 'latest').as_posix()}\n"
        f"  summaries_dir: {(repo / 'sandbox' / 'summaries').as_posix()}\n"
        f"  runs_dir: {(state / 'runs').as_posix()}\n"
        f"  context_dir: {(repo / 'abr_orchestrator' / 'context').as_posix()}"
    )
    return (
        f"user_id: {user_id}\nrole: {role}\ntime: {now}\n"
        f"queue_depth: {depth}\nrunning: {'yes' if running else 'no'}\nfailures: {ids}\n"
        + paths
    )
```

Keep `paths` last so the static prefix stays cacheable.

## 3. Grant read-only access to summaries (`abr_orchestrator/sandbox.py`)

`read_summary` returns null today because the runner never sets
`summary_path`. The skills read summary files by name instead, which needs a
grant:

```python
def build_manifest(scratch: Path, logs: Path, runs: Path) -> Manifest:
    ...
    summaries = _REPO / "sandbox" / "summaries"
    grants = [
        _ro(logs),
        _ro(runs),
        _ro(Path(__file__).resolve().parent / "context"),
    ]
    if summaries.is_dir():
        grants.append(_ro(summaries))
```

Without this, the skills say summaries are unreadable and continue from
`stdout.log` markers.

## 4. Raise the turn budget (`orchestrator.yaml`)

`max_turns` is 10 and is enforced by `Runner.run`. A typical request spends one
turn on the router, one on a task skill, two to four on tools, and one on the
answer. Reports and failure investigations need more. Add to the config (the
code defaults and their tests stay unchanged):

```yaml
model:
  # ...
  max_turns: 20
```

`max_tool_calls` is parsed but not enforced anywhere yet.

## Known gaps the skills work around

These are documented in the skills so the model answers honestly. Fixing them
in code would let the skills get shorter.

| Gap | Where | Skill behavior today |
|---|---|---|
| `file_ticket` targets the robot's latest protocol run and drops `notes` | `abr_orchestrator/adapters.py` | `ticket-filing` warns and asks before filing |
| No duplicate check; `tickets` table is never written | `abr_runner`, Jira agent prompt | `ticket-filing` greps `stdout.log` for `RQA-` keys first |
| `summary_path` never set on runs | `abr_runner/runner.py` | Skills find summaries by filename |
| `run_metrics` usually empty (no `run_log.json` in run dirs) | `extract_metrics` | `fleet-report` counts from stdout markers and says metrics are absent |
| `logs/latest` is shared by every robot | `logs/artifact_cache.py` | Identity check before use |
| `abr10`/`abr14` `input()` prompts under the runner | drivers | Reported as "stopped after an error", not a new bug |
| Driver stdout lines have no timestamps | drivers | Reports attribute Jira keys to whole runs, not times |

## Test

`tests/test_orchestrator_skills.py` checks the folder layout and frontmatter so
an edit cannot silently break routing.
