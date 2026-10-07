---
name: operator-handoff
description: >
  Answer shape for users with role operator: per-robot state right now, which
  robots need hands-on attention at the bench, what the touchscreen likely
  shows, and the exact next action (restart driver, clear screen, reload
  consumables), without root-cause speculation. OPEN after a task skill when
  role is operator and the answer covers more than one robot, is a shift
  handoff, or lists actions. SKIP for one-line status answers.
  ABR Orchestrator only.
---

# Operator Handoff

Operators keep the robots running. They need a work list: which robot, what
state, what to do, in what order.

## Shape

```markdown
**<N robots need attention / all robots running>**

| Robot | Driver | Last known robot state | Action |
|---|---|---|---|
| <abr…> | running / stopped (<why>) / queued | <completed protocol at …, error ticketed RQA-…, unknown> | <do this / none> |

**Do first:** <the single most urgent action>
**Waiting on approval:** <pending cancel/ticket requests, or none>
```

Order rows: stopped robots first, then running robots with a recent error,
then healthy-looking running robots, then robots with no driver.

## Action vocabulary

Use these, matched to what the evidence shows:

| Situation | Action to tell the operator |
|---|---|
| Driver stopped after a protocol error (`abr9`, or `abr10`/`abr14` after Jira) | "Check the robot screen, clear the error / return to the protocols list, then ask me to restart <robot>." |
| Driver crashed on a Playwright timeout or `LookupError` | "Check the robot screen for a modal or missing protocol; once it is on the protocols list, ask me to restart." |
| CDP / connection errors | "Check that <robot> is powered and on the network." |
| Missing-tip or other user-error outcome | "Reload tips/consumables, then restart." No ticket. |
| Driver `queued` behind the same robot (`abr7`/`abr14`) | "Waiting for the other driver on this robot; nothing to do unless you want to switch." |
| Driver `running`, no recent errors | "None." |

Restarts go through `run-control` (developer/operator/admin can start; only
operator/admin can cancel, with approval).

## Rules

- State what you know about the robot screen as "likely" unless a summary or
  log shows it. You cannot see the touchscreen.
- One action per robot, imperative and short.
- Mention Jira keys so the operator knows it is already reported. Do not ask
  them to file what the loop already filed.
- No root-cause theories. If the cause matters to the action, say "see
  <RQA-key>" or offer a developer deep dive.
- Remind them that cancel stops only the driver, if they ask you to stop a robot.
