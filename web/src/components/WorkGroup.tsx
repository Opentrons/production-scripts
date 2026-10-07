import { ChainOfThought, ChainOfThoughtContent, ChainOfThoughtHeader, ChainOfThoughtStep } from "@/components/ai-elements/chain-of-thought";
import {
  Confirmation,
  ConfirmationAction,
  ConfirmationActions,
  ConfirmationRequest,
  ConfirmationTitle,
} from "@/components/ai-elements/confirmation";
import { Shimmer } from "@/components/ai-elements/shimmer";
import { Tool, ToolContent, ToolHeader, ToolInput, ToolOutput } from "@/components/ai-elements/tool";
import type { ToolUIPart } from "ai";
import { useEffect, useState } from "react";
import { isSubAgent, toolLabel } from "../lib/tool-labels";
import type { Role, UiPart } from "../lib/types";
import { approvalCopy, canApprove } from "./ApprovalCard";

function toolState(part: UiPart): ToolUIPart["state"] {
  const state = part.state;
  if (
    state === "input-streaming" ||
    state === "input-available" ||
    state === "approval-requested" ||
    state === "approval-responded" ||
    state === "output-available" ||
    state === "output-error" ||
    state === "output-denied"
  ) {
    return state;
  }
  return "input-available";
}

export function WorkGroup({
  parts,
  streaming,
  role,
  who,
  onDecide,
}: {
  parts: UiPart[];
  streaming: boolean;
  role: Role;
  who: string;
  onDecide: (approvalId: string, approved: boolean) => void;
}) {
  const pending = parts.some((part) => part.state === "approval-requested");
  const failed = parts.filter((part) => part.state === "output-error").length;
  const [open, setOpen] = useState(pending);
  useEffect(() => {
    if (pending) setOpen(true);
  }, [pending]);
  const labels = parts.map((part) =>
    toolLabel(part.toolName || part.type.replace(/^tool-/, ""), part.input, part.state === "output-available" || part.state === "output-denied"),
  );
  const activeIndex = parts.findIndex((part) => part.state === "input-streaming" || part.state === "input-available");
  const working = streaming && activeIndex >= 0;
  const summary = `${parts.length} ${parts.length === 1 ? "step" : "steps"}${failed ? `, ${failed} failed` : ""}`;

  return (
    <ChainOfThought open={open} onOpenChange={setOpen} className="space-y-0 rounded-lg border bg-card px-3 py-2">
      <ChainOfThoughtHeader className="min-w-0">
        <span className="flex min-w-0 items-center gap-2">
          <span className="truncate">{working ? <Shimmer>{labels[activeIndex]}</Shimmer> : labels.at(-1)}</span>
          <span className="nums shrink-0 text-[12px] text-muted-foreground">· {summary}</span>
        </span>
      </ChainOfThoughtHeader>
      <ChainOfThoughtContent className="mt-3 mb-1">
        {parts.map((part) => {
          const name = part.toolName || part.type.replace(/^tool-/, "");
          const state = toolState(part);
          const done = state === "output-available" || state === "output-denied" || state === "output-error";
          const label = toolLabel(name, part.input, done);
          const active = state === "input-streaming" || state === "input-available";
          const type = (part.type.startsWith("tool-") ? part.type : `tool-${name}`) as ToolUIPart["type"];
          const skill = label.startsWith("Opened the") || label.startsWith("Opening the");
          const copy = approvalCopy(name, part.input);
          return (
            <ChainOfThoughtStep key={part.toolCallId || label} label={active ? <Shimmer>{label}</Shimmer> : label} status={active ? "active" : "complete"} description={isSubAgent(name) ? part.type : undefined}>
              {!skill && (
                <Tool defaultOpen={state === "approval-requested"} className="mb-0 bg-background/60">
                  <ToolHeader title={name} type={type} state={state} />
                  <ToolContent>
                    <ToolInput input={part.input} />
                    <ToolOutput output={part.output} errorText={part.errorText} />
                    {part.approval?.id && (
                      <Confirmation
                        approval={
                          typeof part.approval.approved === "boolean"
                            ? { id: part.approval.id, approved: part.approval.approved }
                            : { id: part.approval.id }
                        }
                        state={state}
                      >
                        <ConfirmationTitle>Approval needed</ConfirmationTitle>
                        <ConfirmationRequest>
                          <p className="max-w-[68ch] text-[15px] leading-6">{copy.body}</p>
                          <p className="text-[13px] text-muted-foreground">Requested by the orchestrator for {who}</p>
                          {canApprove(role, name) ? (
                            <ConfirmationActions>
                              <ConfirmationAction variant="outline" onClick={() => onDecide(part.approval?.id || "", false)}>
                                Deny
                              </ConfirmationAction>
                              <ConfirmationAction onClick={() => onDecide(part.approval?.id || "", true)}>{copy.verb}</ConfirmationAction>
                            </ConfirmationActions>
                          ) : (
                            <p className="text-[13px] text-muted-foreground">An operator or admin needs to approve this.</p>
                          )}
                        </ConfirmationRequest>
                      </Confirmation>
                    )}
                  </ToolContent>
                </Tool>
              )}
            </ChainOfThoughtStep>
          );
        })}
      </ChainOfThoughtContent>
    </ChainOfThought>
  );
}
