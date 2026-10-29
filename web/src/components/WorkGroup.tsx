import { ChainOfThought, ChainOfThoughtContent, ChainOfThoughtHeader, ChainOfThoughtStep } from "@/components/ai-elements/chain-of-thought";
import { Shimmer } from "@/components/ai-elements/shimmer";
import { Tool, ToolContent, ToolHeader, ToolInput, ToolOutput } from "@/components/ai-elements/tool";
import type { ToolUIPart } from "ai";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { isSkillRead, isSubAgent, toolLabel } from "../lib/tool-labels";
import type { UiPart } from "../lib/types";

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

export function WorkGroup({ parts, streaming }: { parts: UiPart[]; streaming: boolean }) {
  const { t } = useTranslation();
  const failed = parts.filter((part) => part.state === "output-error").length;
  const [open, setOpen] = useState(false);
  const labels = parts.map((part) =>
    toolLabel(part.toolName || part.type.replace(/^tool-/, ""), part.input, part.state === "output-available" || part.state === "output-denied"),
  );
  const activeIndex = parts.findIndex((part) => part.state === "input-streaming" || part.state === "input-available");
  const working = streaming && activeIndex >= 0;
  const steps = parts.length === 1 ? t("common.oneStep", { count: parts.length }) : t("common.stepsCount", { count: parts.length });
  const summary = failed ? t("common.stepsFailed", { steps, failed }) : steps;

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
          const skill = isSkillRead(part.input);
          return (
            <ChainOfThoughtStep key={part.toolCallId || label} label={active ? <Shimmer>{label}</Shimmer> : label} status={active ? "active" : "complete"} description={isSubAgent(name) ? part.type : undefined}>
              {!skill && (
                <Tool className="mb-0 bg-background/60">
                  <ToolHeader title={name} type={type} state={state} />
                  <ToolContent>
                    <ToolInput input={part.input} />
                    <ToolOutput output={part.output} errorText={part.errorText} />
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
