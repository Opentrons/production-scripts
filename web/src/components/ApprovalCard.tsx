import {
  Confirmation,
  ConfirmationAccepted,
  ConfirmationAction,
  ConfirmationActions,
  ConfirmationRejected,
  ConfirmationRequest,
  ConfirmationTitle,
} from "@/components/ai-elements/confirmation";
import type { Role } from "../lib/types";
import { robotName } from "../lib/robot";

export function canApprove(role: Role, tool: string): boolean {
  if (tool === "cancel_run") return role === "operator" || role === "admin";
  if (tool === "file_ticket") return role === "developer" || role === "operator" || role === "admin";
  return role === "operator" || role === "admin";
}

export function approvalCopy(tool: string, input: unknown): { body: string; verb: string } {
  const record = input && typeof input === "object" ? (input as Record<string, unknown>) : {};
  const run = typeof record.run_id === "string" ? record.run_id.slice(0, 8) : "";
  const script = typeof record.script_id === "string" ? record.script_id : "";
  if (tool === "file_ticket") {
    const robot = typeof record.robot === "string" ? record.robot : "";
    return {
      body: `File a new Jira bug for ${robot ? `${robot}'s latest protocol run` : "this protocol run"}. It goes to project RQA under epic RQA-6052. The Jira agent may decide not to file if it is user error.`,
      verb: "File ticket",
    };
  }
  return {
    body: `Stop the ${script ? robotName(script) : "driver"}${run ? ` for run ${run}` : ""}. Stopping the driver does not stop the protocol on the robot.`,
    verb: "Stop driver",
  };
}

export function ApprovalCard({
  tool,
  input,
  role,
  who,
  approvalId,
  onDecide,
}: {
  tool: string;
  input: unknown;
  role: Role;
  who: string;
  approvalId: string;
  onDecide: (approved: boolean) => void;
}) {
  const allowed = canApprove(role, tool);
  const copy = approvalCopy(tool, input);
  return (
    <div
      tabIndex={0}
      className="outline-none"
      onKeyDown={(event) => {
        if (!allowed) return;
        if (event.key === "a" || event.key === "A") onDecide(true);
        if (event.key === "d" || event.key === "D") onDecide(false);
      }}
    >
      <Confirmation approval={{ id: approvalId }} state="approval-requested">
        <ConfirmationTitle>Are you sure?</ConfirmationTitle>
        <ConfirmationRequest>
          <p className="max-w-[68ch] text-[15px] leading-6">{copy.body}</p>
          <p className="text-[13px] text-muted-foreground">Requested by the orchestrator for {who}</p>
          {allowed ? (
            <ConfirmationActions>
              <ConfirmationAction variant="outline" className="h-11" onClick={() => onDecide(false)}>
                No
              </ConfirmationAction>
              <ConfirmationAction className="h-11" onClick={() => onDecide(true)}>
                {copy.verb}
              </ConfirmationAction>
            </ConfirmationActions>
          ) : (
            <p className="text-[13px] text-muted-foreground">Only an operator or admin can confirm this.</p>
          )}
        </ConfirmationRequest>
        <ConfirmationAccepted>Confirmed.</ConfirmationAccepted>
        <ConfirmationRejected>Cancelled.</ConfirmationRejected>
      </Confirmation>
    </div>
  );
}
