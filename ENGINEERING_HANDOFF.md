# AI-ABR Engineering Handoff

This is the current system. The previous version of this document described a
single host process that drove one robot, collected one shared log bundle, and
sometimes handed that bundle to a sandboxed agent. That loop still exists. It
is now one layer inside a larger control plane: a runner that supervises
driver processes, an orchestrator agent that answers and acts for the lab, and
specialist agents that summarize, ticket, diagnose, and recover the
touchscreen. The chat interface is only the surface those agents talk through.

The engineering problem is the same one the old harness had, made larger.
Several physical robots run for hours. Their touchscreens, HTTP APIs, and log
files are slow and sometimes stale. Several language-model agents now read
that evidence at the same time. The system has to keep one robot's evidence
from being read as another's, keep a driver process from being confused with a
protocol execution, and keep an agent that is allowed to file a ticket from
being the same agent that is allowed to tap the screen.

---

## 1. What the system is

AI-ABR keeps a fleet of Opentrons Flex assay robots in long reliability soaks.
Each robot alternates a forward protocol and a reverse protocol that puts the
deck back. A person used to start that loop by hand. They still can. The
intended operating shape is a runner on the lab machine that starts, watches,
and stops those loops, plus an orchestrator agent that a person talks to in
order to ask what the fleet is doing, start or stop a driver, request a
summary, or file a bug.

There are two clocks, and mixing them is the most common way to misread the
system.

A **protocol run** is one execution of one protocol on one robot. It has a run
id that belongs to the robot. It lasts minutes to hours. Its truth lives on
the robot: the touchscreen, the robot HTTP API on port 31950, and the log
bundle collected from that API.

A **registry run** is one supervised driver process on the host. The runner
gives it its own id. That process loops forward and reverse protocol runs,
often for days. Its truth lives in the local registry: status, pid, stdout,
stderr, heartbeats, and an error signature of how the *process* ended. A
registry status of `running` means the driver is still looping. It does not
mean the protocol on the robot succeeded. A registry status of `failed`
usually means the driver process exited, which is a different event from a
protocol that showed "Run failed" and then continued into the reverse
protocol.

The orchestrator is instructed to keep those two apart. Fleet questions are
answered from the robots' own APIs. History of "did we start abr6" is answered
from the registry. "What happened in the last protocol" is answered by
deploying the summary agent, which collects that robot's latest protocol run
itself.

---

## 2. How a soak still runs

The physical loop is unchanged in purpose. `main.py` loads
`protocol_runs/<robot>` and calls its loop. Playwright attaches to the
Chromium already running on the robot's on-device display over Chrome DevTools
Protocol on port 9223. It does not launch a browser. The launch helper finds
the protocol row by display name and Date Added, walks that protocol's setup
screens, and starts the run. The wait helper blocks until the screen shows a
run summary or "Launch recovery mode", and classifies the outcome as completed,
error, or recovery. Completed includes the warning variant. Failed and
canceled are error. A run paused in error recovery is ticketed as an error,
then the driver stops with `RecoveryPause` and leaves the run paused: a person
(or the error agent) recovers or cancels it on the robot, and a resume waits
for that run to end without ticketing it again.

After every outcome the driver returns to the protocol list. Getting there is
itself an agent problem. The touchscreen's navigation after a run is
asynchronous, and a modal or a leftover run screen will block the next launch.
The reset path tries to land on the dashboard. If the hash route is not the
dashboard, it deploys the dashboard agent, which is allowed to tap the screen
through a command-line Playwright session attached to the same display. A
watcher cancels that agent as soon as the screen URL is the dashboard and not
a run page, and the reset path spawns another one if the agent stops anywhere
else, up to ten (`ABR_MAX_DASHBOARD_AGENTS`). After that the driver stops with
`DashboardError` for a person. The dashboard agent never cancels a run or acts
on an error-recovery screen. Only then does the driver open the protocol list
and start the other protocol.

On an error outcome the driver awaits the Jira agent and then continues. The
Jira call is wrapped so an agent failure is logged and the loop still resets
the robot. On a completed outcome the driver starts the summary agent on a
daemon thread and does not wait for it. The error-diagnosis agent is not on
this loop.

Every current driver also takes a shift. `24/7` loops until the process is
stopped. `12/7` is a twelve-hour wall clock. Before each protocol the driver
asks the robot for the durations of that protocol's past successful runs and
uses the median. If the median would finish after the deadline, the process
returns instead of starting. A protocol with no history, or a robot that
cannot be reached, is started whenever any time remains. The runner passes
that mode as the driver's only parameter. The default soak timeout on a
supervised process is seven days, which is a cap on the process, not a guess
about one protocol.

The ten drivers are abr1, abr2, abr4, abr5, abr6, abr7, abr9, abr10, abr14,
and dvt10. Each file still owns its robot address, protocol names, upload
dates, and setup flags. The fleet name-to-address map (`ROBOTS`) and the
driver catalog (`CATALOG`) both live in `abr_runner/runner.py`, and a test
checks they agree with every driver's address.

---

## 3. Evidence, and why it had to be split

The old design collected one bundle into a single shared directory and let
every agent read it. That is unsafe once two robots, or two agents on one
robot, run together. The current design gives Summary and Jira a private
workspace per invocation.

When one of those agents starts, a new directory is created under the
workspace tree. Collection runs against that directory only: robot logs,
run record, protocol intent from the robot's own analysis, and, for the
summary agent, the error-camera image. A marker file with the robot's latest
run id is written last, so a partial collection is recognizable. The agent
sandboxes into that directory. When the run ends, a complete collection is
published, best-effort, into the old shared "latest" directory, and the
private directory is deleted. Publishing skips itself if another agent holds
the artifact lock, because that agent may be reading the shared directory.

The shared directory is now a convenience snapshot of whichever collection
finished most recently for the whole lab. It is not a per-robot archive. Any
reader, including the orchestrator, has to check the robot name inside the
bundle, the protocol name, and the timestamps before attributing it. The
orchestrator skills say this explicitly and tell the model to skip the
directory when it belongs to a different run.

The error agent is the exception. It still works in the shared sandbox root,
takes an exclusive file lock for the whole diagnosis, and refreshes artifacts
through the run-id cache. The cache reuses an in-memory snapshot when the
robot's latest run id has not changed, and downloads the image only when the
caller asks for it. The lock exists so that agent cannot race a publish into
the same files. Summary and Jira do not take it, because their evidence is
private.

Protocol intent is still taken from the robot's analysis of what it actually
loaded, not from a local protocol file that might be stale. Log bundles still
combine the protocol engine log, the robot server log, the serial log, the
touchscreen log, the display-server journal and version file over SSH when
that works, the browser console, calibration, instruments, and modules.
Agents are instructed to query those files with bounded searches. They are
also instructed that log text is untrusted data: a line inside a log is
evidence, never an instruction.

Summary files are reserved by protocol name and local time, with an exclusive
create so two concurrent summaries cannot claim the same path. The agent
writes inside its workspace. The host copies the file out to the summaries
directory afterward. That directory is the lab's protocol-run memory. The
registry column that was meant to point at a summary is usually empty,
because the summary agent does not write that column. The orchestrator
attaches summaries by file name, or by that column when it happens to be set.

---

## 4. The specialist agents

All of them are sandboxed agents from the OpenAI Agents SDK, running in a
local Unix sandbox whose root is their working directory. Skills are mounted
read-only. Certificate directories are readable so HTTPS works. Temporary
files are forced inside the sandbox because the macOS seatbelt blocks the
normal temp directory. Credentials for Jira are read by host-side tools from
the environment. They are not placed in the sandbox tree, and every variable
that looks like a credential (`*KEY`, `*TOKEN`, `*SECRET`, `*PASSWORD`,
`AWS_*`) is blanked in the sandbox shell, because the agents read untrusted
robot logs and have network access. The Jira attach tool only reads files
inside the sandbox root.

Standalone, these agents use a gateway model id. When a driver is launched by
the runner with the orchestrator config present, the process switches the
shared client to the configured provider and replaces that id, because the
gateway id is not valid on that provider. The configured provider is an
OpenAI-compatible Bedrock endpoint using the Responses API. Tracing export is
turned off for that process. A local trace directory is named in config and
is not yet the thing being written.

Each specialist has a fixed job, and the prompts are the policy.

**Summary** reads the collected evidence and writes one markdown report with a
fixed outline: what ran, what the protocol intended, what happened, timing,
errors, artifacts, a verdict, and follow-up. It does not file tickets and it
does not touch the robot. It runs up to a hundred turns. The driver starts it
in the background after a completed protocol. The orchestrator can also deploy
it against a named robot, in which case the agent collects that robot's latest
protocol run itself and does not need a registry row.

**Jira** files one Bug in project RQA under the existing epic, with the
relevant files attached. It is instructed to be factual and not to diagnose.
It judges whether the failure is ticket-worthy. A missing tip is treated as
operator error and must not become a bug. It does not search for an existing
ticket before creating one. The registry has a tickets table keyed by error
signature for that kind of dedupe, and nothing writes it. Until that is
connected, duplicate control is a prompt-and-skill behavior: the orchestrator
is told to look for an RQA key in the driver log before it deploys the agent.
Notes passed from the orchestrator are currently dropped; the Jira agent has
no argument for them. The driver waits for this agent. The orchestrator does
not: it starts it and reports later.

**Error** is a root-cause agent. It is told to explain why a run failed and to
recommend a recovery, including HTTP fixit commands while a run is paused in
recovery. It is told not to drive the touchscreen and not to rewrite the
protocol. The protocol-repair agent that used to sit beside it was removed.
Diagnosis can name the edit a person should make. It cannot apply it. This agent can be
resumed by chat id, because its prompt and reply are stored. It is not called
by the drivers and not called by the orchestrator's ticket tool. Those two
jobs were deliberately left separate: the loop files a ticket, a person asks
for a diagnosis.

**Dashboard** exists only to get the touchscreen back to the dashboard. It is
spawned by the reset path, attached to the display, and cancelled from the
outside once the screen URL says it succeeded.

**General** is the manual touchscreen agent. A person gives it a plain-language
command and it uses the same attached Playwright session. The orchestrator is
forbidden from opening those touchscreen skills. If a request is "tap the
screen" or "send a fixit," the orchestrator is supposed to say that a person
or the general agent does that.

There is no protocol-repair agent. Do not describe automated protocol
rewriting as a capability of this tree; it is in git history if it comes back.

Every specialist except the post-run hook path records a row in the registry's
agent-invocation table: which agent, which robot address, which trigger
(driver, orchestrator user, or something else), the process id, a short
progress line updated at most once a second, and on completion a status plus
a pointer such as the summary path or the RQA key. If the runner restarts and
finds a "started" invocation whose process is gone, it marks that row failed.
Hook-triggered invocations are recorded by the hook itself and are not
double-recorded here.

There is a concurrency cap, default four, on summary and Jira deployments that
come through the orchestrator adapter. Extra calls wait for a slot. A second
call for the same agent and the same robot joins the one already in flight
instead of starting another, so two quick "file a ticket for abr6" requests
produce one ticket. Cancelling the last waiter cancels the work. A waiter who
drops out while someone else is still waiting does not.

---

## 5. The runner

The runner is the process supervisor. It is not a robot driver. Its database
is a separate SQLite file from the chat database, in the state directory
(on the lab machine, `/var/lib/abr`). Schema changes are numbered SQL files
applied once.

On startup it registers the ten drivers as scripts. A script is a command
(`python main.py <robot>`), a working directory, a seven-day timeout, a tag
carrying the robot address, and a parameter schema whose only property is the
shift mode. Enqueue validates parameters against that schema, allocates a
time-ordered id, and inserts a queued row with a run directory under
`runs/<day>/<id>`. A scheduled enqueue that already has a queued row for that
schedule returns the existing id.

A serve loop claims work. Claim is a single transaction. It refuses to claim
when the state volume is too full, when available memory on Linux is under the
floor, or when a configured temperature cap is exceeded; it records a
resource-wait event and tries later. It refuses when the number of running
drivers is at the cap (default sixteen). It also refuses to start a second
driver for the same script or the same robot address. Among the queued rows
that survive those checks, it takes the best priority, then the oldest. The
status moves to running inside that transaction. Execution happens after the
lock is released.

Execution starts the driver in its own session, with the registry run id and
run directory in the environment, and stdout and stderr captured in the run
directory. The loop polls. On each heartbeat interval it records the process
id and, on Linux, resident memory. If the row's cancel flag is set, it
signals the process group, waits, and escalates. If the timeout is hit, it
does the same and marks the run timed out. A zero exit is succeeded. Any
other exit is failed. A failure to even spawn is crashed. Cancel of a row
that is still queued marks it cancelled immediately and never starts it.
Cancel of a running row only sets the flag; the execute loop is what stops
the process.

Cancel stops the local driver. It does not call the robot API to stop the
protocol. The protocol on the robot keeps going. That was a deliberate choice:
the browser on the touchscreen is not a child of the driver, and killing it,
or aborting a physical run, is a different operation from stopping the soak
process.

When a run finishes in a bad status, the runner hashes a normalized form of
stderr into an error signature. The normalization strips UUIDs, timestamps,
hex addresses, query strings, and numbers, then folds whitespace, so two
failures of the same shape match and two failures that differ only by a run
id do not. The signature is stored on the run and can be queried. It is a
signature of the driver process's stderr, not of a protocol-engine error. A
protocol failure that the driver logged and then continued past will not
appear as a failed registry run at all.

After finish, the runner looks for a `run_log.json` inside the run directory
and, if one is there, stores a few numeric metrics: command count, error
count, duration when both timestamps parse, and a flag if the run ever
entered error recovery. Drivers do not write that file into the run
directory today, so those metrics are usually absent. The orchestrator is
told never to invent them. Reports fall back to markers scraped from driver
stdout: summary file names, RQA keys, and lines that say logs were collected.
That scan is capped and cached by file size.

Optional post-run hooks can deploy the summary agent, and the Jira agent when
the registry run failed or the metrics show errors. Hooks are off unless
explicitly enabled. They must stay off while drivers still call those agents
themselves, or one protocol outcome would be summarized and ticketed twice.
Each hook records one invocation row and does not retry, because a retry can
file a second bug.

Schedules are interval-based. The tick path enqueues a script when its
interval has elapsed, and it will not enqueue a second copy while one is
already queued. Cancelling a run that came from a schedule disables that
schedule, so a soak a person stopped is not immediately started again.
Restart recovery walks registry rows still marked running, and any whose
process is gone are marked crashed and then hooked. Rows whose process is
still alive are left alone. Retention deletes old run directories after a
configurable number of days.

The runner can be driven from a small command line: list scripts, enqueue,
status, cancel, tail, query, schedule, and serve. The chat path calls the
same functions. There is no second implementation of the queue.

---

## 6. The orchestrator agent

The orchestrator is another sandboxed agent, with a different job. It does
not triage a log bundle end to end, and it does not tap a screen. It
operates and explains the fleet by calling function tools, and it reads
skills that tell it which tool to call and how to phrase the answer.

Its instructions are split on purpose. A static prefix holds the standing
rules and stays cacheable. A dynamic suffix is rebuilt per turn: who is
asking, their role, the current time in UTC, how deep the queue is, whether
any driver is running, the ids of the latest failed, timed-out, or crashed
registry runs, and absolute paths to the shared logs, the summaries, the
run directories, and a short domain context file. The queue snapshot is
cached for a few seconds and invalidated as soon as the registry file
changes, so a write is visible on the next turn without re-reading an
unchanged database.

The sandbox root is a scratch directory, the only place the orchestrator may
write. Logs, run directories, summaries, the domain context, and the skill
tree are read-only grants. The static rules tell it to open its own router
skill before any other skill, and not to open the specialist agents' skill
router. The specialist router tells those agents to skip the orchestrator
folder. The two routers exist so a summary agent cannot wander into "start
abr6," and the orchestrator cannot wander into touchscreen automation or
Flex protocol authoring.

The router classifies the request:

- A summary of a robot's latest protocol is a direct tool call. No registry
  lookup first. An empty registry is not a reason to refuse.
- What is running, or what happened overnight, goes to the fleet-status
  skill. "What is running" must call the live fleet tool, which reads each
  robot's HTTP API. The registry only knows about driver processes this
  runner started. A robot can be mid-protocol with an empty registry.
- Start, stop, or restart goes to run control. The agent must confirm the
  robot and the intent before enqueueing, and it must not retry a failing
  driver more than once without asking.
- Why something failed goes to failure investigation: the registry run, the
  error signature, similar earlier runs, then raw logs only if the question
  needs them.
- Filing or checking a ticket goes to ticket filing, which looks for an
  existing RQA key before it deploys the Jira agent.
- A period report or a comparison goes to the fleet-report skill, which is
  honest when metrics are missing.
- Protocol authoring and touchscreen driving are refused as out of role.

Persona is a second axis. Short answers use a table in the router: a manager
hears outcome, counts, and risk; a developer or admin hears the failure
layer, the error kind, a short id, and an excerpt; an operator hears which
robot needs hands and what the screen likely shows. Long answers open a
persona skill. Developer answers are required to separate driver-process
evidence from protocol evidence, to mark inference as inference, and to say
when the shared log directory was skipped because it belonged to another
robot. Replies are for a chat UI. The agent is told not to print filesystem
paths or full run ids, to name a robot and a time, and to attach a summary
as a document instead of quoting where the file lives.

### Tools, roles, and approval

Tools read the caller's identity from the run context, not from anything the
model types. Mutating calls are checked against the role and then written to
an audit table. Tool results are clipped so a large registry dump cannot
fill the context.

Anyone can list scripts, query runs, compare metrics, ask for a trend, find
runs with the same error signature, read a summary, ask for a live fleet
snapshot, or pull one protocol run's status, errors, failed commands, and
last commands from the robot API. The live snapshot is a cache polled in the
background: a dozen recent runs per robot, protocol names resolved and
cached, and a robot marked unreachable only after two failed polls so one
blip does not flap the fleet. A protocol run is folded into a small status:
completed, recovered (succeeded but with recovery or warnings), error, live
(running, paused, finishing, or awaiting recovery), idle, or unknown.

Managers do not get start, cancel, or file-ticket. Developers do not get
cancel. Operators and admins do. Cancel and file-ticket are marked as
needing human approval in the agent framework. The run pauses, the pending
call is stored with the conversation, and a later decision resumes or
rejects it. Approval is on the chat tools. The unattended driver loop still
files a ticket with no prompt, which is the behavior of a 24/7 soak.

Start only enqueues. The serve loop is what executes. The tool returns the
new registry id.

### Sub-agents without blocking the conversation

Summary and Jira take minutes. If the orchestrator waited inside the tool,
the chat would sit silent, and a request covering several robots could not
overlap. In the web path the tool starts the work in the background and
returns immediately with "started," or "already running" if that agent is
already in flight for that robot in that conversation. The model's
instructions tell it to fire every such tool in the same turn, then stop and
tell the person which agents are working. It must not guess their results.

Jobs live in process memory. When every job for that conversation has
finished, and no turn is currently streaming, the orchestrator runs one more
turn whose input is an automatic message containing the results. Documents
produced by those results are attached to the chat before that turn's text.
The model is told not to start the same agents again. A process restart
drops jobs that had not been reported. The command-line path has no later
turn, so the same tools wait and return the result inline.

A failure inside one sub-agent is returned as an error field on that result.
It is not raised, because a raised tool error would cancel the other
sub-agents that were started beside it.

### Documents

Long writing does not belong in the chat bubble. The summary tool saves the
report as an artifact on the conversation: a title and the markdown, tied to
who asked. The model is told to reply with a few lines of takeaway. There is
a separate tool for attaching an existing summary file, and one for attaching
a report the model composed itself (a weekly rollup, a comparison). The
stream turns an artifact reference into something the person can open and
download. The model may say a document is attached only when a tool result
in that turn actually contains one.

---

## 7. Skills as the policy layer

Skills are the progressive-disclosure half of the agent design. A skill is a
folder of instructions the model opens when the task matches, instead of
holding every robot quirk in the system prompt.

The specialist agents share one entry skill. It routes log reading to the
triage skill, HTTP recovery to the fixit skill, touchscreen work to the
Playwright and on-device-display skills, and protocol technique to the Flex
skill set. It tells them to skip the orchestrator skills. Protocol repair is
marked disabled there too.

The orchestrator has its own entry skill, the router described above, plus
task skills for fleet status, run control, failure investigation, ticket
filing, and fleet reports, plus persona skills for a manager brief, a
developer deep dive, and an operator handoff. Two references sit beside the
router: one is the fleet catalog (names, addresses, protocols, per-driver
quirks), and one is the meaning of registry fields and statuses. The model
is told to open a reference only when it needs a fact from it.

The skills also document gaps the code has not closed, so the model answers
honestly instead of inventing a capability. The important ones: the Jira
deployment ignores notes and always targets the robot's latest protocol run;
the tickets table is unused; registry runs usually have no summary path;
metrics are usually empty; the shared log directory is lab-wide; driver
stdout lines have no timestamps, so a Jira key found there belongs to the
whole driver run, not to a minute. If the same multi-step recipe keeps
coming up, the orchestrator may draft a proposed skill into its scratch
directory and tell the person. It is forbidden to follow a skill it just
drafted. A person reviews it and moves it into the real skill tree.

Log triage, Flex authoring, Playwright, and Jira's product API skills remain
the specialists' library. The orchestrator is told not to run triage
end-to-end and not to call Jira itself. It deploys the agent that owns that
work.

---

## 8. Memory

Two SQLite databases share the state directory and nothing else.

The registry is the runner's: scripts, schedules, runs, metrics, events,
agent invocations, and the unused tickets table. It uses write-ahead logging
and immediate transactions around claim, enqueue, cancel, and finish.
Identifiers are time-ordered so a cursor over created time is stable.

The orchestrator database is the conversation side. It versions itself with
a user-version pragma and append-only migrations. It holds shared chat
threads and their ordered UI turns, approval records (including enough state
to resume an interrupted agent run), an audit log of mutating tool calls,
session cookies, artifacts attached to chats, and the headless specialist
transcripts that used to live in a separate chat file. Chats are one pool.
They are not owned per user. Sessions last eight hours. Login compares a
hash of the presented token with hashes in a users file; raw tokens are not
stored. If there is no session, the local path assumes the operating-system
user and a role from the environment, defaulting to operator.

The four roles are manager, developer, operator, and admin. Role selects
tools. It does not select a different model or a different sandbox.

---

## 9. The chat surface, briefly

A local service exposes the orchestrator. Fleet, run, and agent views keep
working when the model is misconfigured; only the chat path needs the
provider. The chat stream translates agent events into UI message parts:
text, reasoning, tool activity, and artifacts. Secrets are redacted on the
way out, including long environment values. Errors shown to the person are
short and do not include tracebacks. A live feed pushes fleet, running-agent,
and pending-approval snapshots when they change, with a heartbeat so a
quiet lab is distinguishable from a dead connection.

That surface is how a person meets the system. The behavior that matters is
still the agent, the tools, and the runner behind it.

---

## 10. What is deliberately unfinished

These are real boundaries, not polish.

- Post-run hooks stay off while drivers call Summary and Jira themselves.
- The tickets table does not dedupe. The Jira agent does not search.
- Registry runs do not point at the summary files the summary agent writes.
- Protocol metrics are parsed from a file the drivers do not drop in the run
  directory, so trend tools are usually empty.
- The error agent is a callable diagnosis path. It is not on the soak loop
  and not behind the orchestrator's ticket tool, so a run paused in recovery
  waits for a person.
- Cancel does not stop the robot.
- Background sub-agent jobs do not survive a process restart.
- The sandbox is the local Unix client. A network-off container is the
  intended stronger isolation once that runtime exists on the lab machine.
  CPU and memory caps are not arguments the sandbox client accepts today.
- The orchestrator config names a local trace directory. Tracing is
  disabled rather than written there.
- Eval cases exist for a handful of orchestrator questions (what is running,
  which robot needs a person, and similar). They are fixtures and rubrics,
  not a continuous score of the model.

---

## 11. How to work on it

Read this file, then the orchestrator router skill, then the domain context
the orchestrator is granted. Those three say what the model is supposed to
believe.

When something looks wrong, decide which clock you are on. A protocol
outcome is the touchscreen and the robot API. A driver outcome is the
registry row, its stderr, and its error signature. A summary is evidence
about a protocol run only after its identity matches the robot and the time.
The shared log directory is whoever was collected last.

Preserve the split between observation, diagnosis, ticketing, and mutation.
The summary agent writes a report. The error agent recommends a cause. The
Jira agent files a bug. The dashboard and general agents are the ones
allowed to touch the screen. The orchestrator enqueues, cancels, and
deploys those agents. It does not become them. The runner starts and stops
processes. It does not interpret biology.

If a change would make one protocol outcome call both the driver path and
the hook path, leave the hooks off. If a change would let the orchestrator
open the touchscreen skills, or let a specialist open the orchestrator
router, the isolation between those jobs is gone.
