import { Shimmer } from "@/components/ai-elements/shimmer";
import { MatrixLoader } from "@/components/ui/matrix-loader";
import { BotIcon, CheckIcon, XIcon } from "lucide-react";
import { motion } from "motion/react";
import { useTranslation } from "react-i18next";
import { subAgent } from "../lib/tool-labels";
import type { ChatJobs } from "../lib/types";

export type SubagentState = { status: "starting" | "running" | "done" | "failed"; error?: string };

export function SubagentCard({ name, input, state }: { name: string; input: unknown; state: SubagentState }) {
  const { t } = useTranslation();
  const { agent, task, doing } = subAgent(name, input);
  const busy = state.status === "starting" || state.status === "running";
  const detail =
    state.status === "starting" ? t("chat.starting") : state.status === "running" ? doing : state.status === "done" ? t("chat.finished") : state.error || t("chat.agentFailed");
  return (
    <div className="flex items-start gap-3 rounded-lg border bg-card px-3 py-2.5" aria-live="polite">
      <span className="mt-0.5 flex size-4 shrink-0 items-center justify-center">
        {busy ? (
          <MatrixLoader variant="scan" />
        ) : state.status === "done" ? (
          <CheckIcon className="size-3.5 text-completed" />
        ) : (
          <XIcon className="size-3.5 text-destructive" />
        )}
      </span>
      <span className="flex min-w-0 flex-col gap-0.5">
        <span className="flex min-w-0 items-baseline gap-2 text-[13px]">
          <span className="truncate font-medium">{task}</span>
          <span className="flex shrink-0 items-center gap-1 text-[12px] text-muted-foreground">
            <BotIcon className="size-3" />
            {agent}
          </span>
        </span>
        <span className="truncate text-[12px] text-muted-foreground">{busy ? <Shimmer>{detail}</Shimmer> : detail}</span>
      </span>
    </div>
  );
}

export function SubagentHold({ status }: { status: ChatJobs }) {
  const { t } = useTranslation();
  const left = status.jobs.filter((job) => !job.done).length;
  const label = left
    ? left === 1
      ? t("chat.waitingOne", { count: left })
      : t("chat.waitingMany", { count: left })
    : t("chat.pickingUp");
  return (
    <motion.span
      className="flex items-center gap-2.5 text-[13px] text-muted-foreground"
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: -4 }}
      transition={{ duration: 0.2, ease: [0.2, 0, 0, 1] }}
      aria-live="polite"
    >
      <MatrixLoader variant="pulse" />
      <Shimmer>{label}</Shimmer>
    </motion.span>
  );
}
