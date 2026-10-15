---
name: developer-deep-dive
description: Answer shape for users with role developer or admin: the specific failure first (layer, exception or error kind/code, command, robot, time), then evidence with short run ids and short log excerpts, recurrence, and open questions. OPEN after a task skill when role is developer/admin and the answer explains a failure, compares runs, or the user asks for detail. SKIP for one-line status answers (the persona table in your instructions is enough). ABR Orchestrator only.
---

# Developer Deep Dive

Developers want enough evidence to act without re-running your searches. Be
precise, cite everything, and separate what you saw from what you infer.

## Shape

```markdown
**<Layer>: <exception or error kind/code> on <robot> at <UTC time>**
<One or two sentences: what failed and the immediate effect on the loop.>

### Evidence
| Item | Value |
|---|---|
| Registry run | `<first 8 of run_id>` (`<script_id>`, `<status>`, exit `<code>`) |
| Window | `<started_at>` → `<finished_at or running>` |
| Driver stderr | `<one exception line>` |
| Protocol error | `<commandType>` `<errorType>`/`<errorCode>` @ `<time>` (robot log, identity checked) |
| Jira | `<RQA-key or none>` |

```text
<≤ 8 lines of the most relevant log excerpt, identifiers kept, noise removed>
```

### Recurrence
<signature matches: run ids and dates; prior Jira keys; or "no earlier match">

### Inference
<what the evidence suggests, marked "likely" with the reason; or "none — evidence is insufficient">

### Open questions / next checks
- <the specific file, artifact, or person that would settle it>
```

## Rules

- Lead with layer + exception or error code. Do not bury it after context.
- Every row names its source (short run id, robot, log, or an attached
  summary). Never write file paths: the reader sees a chat UI, not this
  machine. Share a summary file with `read_summary`, which attaches it. If you did not check
  something, write `not checked`, not a guess.
- Quote at most 8 lines of logs, and only lines you actually read. Strip
  `stop_requested` and other noise first.
- Keep driver evidence (stderr, signatures) and protocol evidence (run_log,
  api.log, Jira) in separate rows. Do not merge them into one story unless the
  timeline links them.
- Say which shared-log identity check you did (`robot_name`, protocol, time),
  or that you skipped `logs/latest` because it belonged to another run.
- Inference is allowed in its own section. Never present it as observed.
- Point to code when the failure is in the harness: `utils/page.py`
  (`tap`, `protocol_row`, `wait_for_run_outcome`, `reset`), `utils/launch.py`,
  `protocol_runs/<robot>.py`, `agent/agent_runner.py`, `logs/artifact_cache.py`.
  Name the function; do not paste code you did not read.
- Admins get the same shape plus any runner facts that matter (schedule
  disabled by a cancel, resource waits, queue position).
