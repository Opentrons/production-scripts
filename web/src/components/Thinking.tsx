import { ChainOfThought, ChainOfThoughtContent, ChainOfThoughtHeader, ChainOfThoughtStep } from "@/components/ai-elements/chain-of-thought";
import { MessageResponse } from "@/components/ai-elements/message";
import { Shimmer } from "@/components/ai-elements/shimmer";
import { getStatusBadge } from "@/components/ai-elements/tool";
import type { ToolUIPart } from "ai";
import { WrenchIcon } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { isSkillRead, toolLabel } from "../lib/tool-labels";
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

function isTool(part: UiPart) {
  return part.type.startsWith("tool-") || part.type === "dynamic-tool";
}

function nameOf(part: UiPart) {
  return part.toolName || part.type.replace(/^tool-/, "");
}

// Reasoning summaries open each section with a bold line, e.g. "**Prioritizing robot attention**".
const HEADING = /^\s*\*\*(.+?)\*\*\s*$/gm;

function headings(parts: UiPart[]) {
  const out: string[] = [];
  for (const part of parts) {
    if (part.type !== "reasoning" || !part.text) continue;
    for (const match of part.text.matchAll(HEADING)) out.push(match[1].trim());
  }
  return out;
}

// Same look as a Tool card header, but not expandable: operators do not need the raw input or output.
function ToolStep({ part, active }: { part: UiPart; active: boolean }) {
  const name = nameOf(part);
  const state = toolState(part);
  const done = state === "output-available" || state === "output-denied" || state === "output-error";
  const label = toolLabel(name, part.input, done);
  const running = active && (state === "input-streaming" || state === "input-available");
  return (
    <ChainOfThoughtStep label={running ? <Shimmer>{label}</Shimmer> : label} status={running ? "active" : "complete"}>
      {!isSkillRead(part.input) && (
        <div className="flex w-full items-center justify-between gap-3 rounded-md border bg-background/60 px-3 py-2">
          <span className="flex min-w-0 items-center gap-2">
            <WrenchIcon className="size-4 shrink-0 text-muted-foreground" />
            <span className="truncate font-medium text-[13px] leading-[18px] text-foreground">{name}</span>
          </span>
          {getStatusBadge(state)}
        </div>
      )}
    </ChainOfThoughtStep>
  );
}

// One block for everything the model does before its answer. Open while it works,
// closed once it stops; a click toggles it either way.
export function Thinking({ parts, active, ms }: { parts: UiPart[]; active: boolean; ms?: number }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(active);
  const wasActive = useRef(active);
  useEffect(() => {
    if (wasActive.current !== active) setOpen(active);
    wasActive.current = active;
  }, [active]);

  const box = useRef<HTMLDivElement>(null);
  const stick = useRef(true);
  useLayoutEffect(() => {
    const el = box.current;
    if (el && open && active && stick.current) el.scrollTop = el.scrollHeight;
  });

  const tools = parts.filter(isTool);
  const failed = tools.filter((part) => part.state === "output-error").length;
  const last = parts.at(-1);
  const runningTool = active && last && isTool(last) && (last.state === "input-streaming" || last.state === "input-available");
  const heading = runningTool ? toolLabel(nameOf(last), last.input, false) : headings(parts).at(-1) || t("chat.reasoning");
  const title = !active && ms !== undefined ? t("chat.thoughtFor", { count: Math.max(1, Math.round(ms / 1000)) }) : heading;
  const steps = tools.length === 1 ? t("common.oneStep", { count: 1 }) : t("common.stepsCount", { count: tools.length });
  const summary = failed ? t("common.stepsFailed", { steps, failed }) : steps;

  return (
    <ChainOfThought open={open} onOpenChange={setOpen} className="space-y-0">
      <ChainOfThoughtHeader className="min-w-0">
        <span className="flex min-w-0 items-center gap-2">
          <span className="truncate">{active ? <Shimmer>{title}</Shimmer> : title}</span>
          {tools.length > 0 && <span className="nums shrink-0 text-[12px] text-muted-foreground">· {summary}</span>}
        </span>
      </ChainOfThoughtHeader>
      <ChainOfThoughtContent className="mt-2 mb-3">
        <div
          ref={box}
          onScroll={(event) => {
            const el = event.currentTarget;
            stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 24;
          }}
          className={`${active ? "max-h-72 overflow-y-auto" : ""} space-y-3 rounded-lg border bg-muted/50 px-4 py-3 text-[13px] text-muted-foreground`}
        >
          {parts.map((part, index) =>
            isTool(part) ? (
              <ToolStep key={part.toolCallId || index} part={part} active={active} />
            ) : (
              <MessageResponse key={index} isAnimating={active && index === parts.length - 1}>
                {part.text || ""}
              </MessageResponse>
            ),
          )}
        </div>
      </ChainOfThoughtContent>
    </ChainOfThought>
  );
}
