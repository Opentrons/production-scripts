import { Shimmer } from "@/components/ai-elements/shimmer";
import { MatrixLoader } from "@/components/ui/matrix-loader";
import { CheckIcon } from "lucide-react";
import { motion } from "motion/react";
import type { ChatJobs, SubagentJob } from "../lib/types";

const NAMES: Record<SubagentJob["agent"], string> = { summary: "Summary agent", jira: "Jira agent" };

function doing(job: SubagentJob) {
  const name = NAMES[job.agent] || "Sub-agent";
  if (job.done) return `${name} finished ${job.robot}`;
  return job.agent === "jira" ? `${name} is filing a bug for ${job.robot}` : `${name} is summarizing ${job.robot}`;
}

export function SubagentHold({ status }: { status: ChatJobs }) {
  const resuming = status.resuming && status.jobs.length === 0;
  return (
    <motion.div
      className="flex flex-col gap-2 rounded-lg border bg-card px-3 py-2.5"
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: -4 }}
      transition={{ duration: 0.2, ease: [0.2, 0, 0, 1] }}
      aria-live="polite"
    >
      {resuming ? (
        <span className="flex items-center gap-2.5 text-[13px]">
          <MatrixLoader variant="pulse" />
          <Shimmer>Picking up the results…</Shimmer>
        </span>
      ) : (
        <>
          <ul className="flex flex-col gap-1.5">
            {status.jobs.map((job) => (
              <li key={job.job_id} className="flex items-center gap-2.5 text-[13px]">
                {job.done ? <CheckIcon className="size-3.5 text-completed" /> : <MatrixLoader variant="scan" />}
                <span className={job.done ? "text-muted-foreground" : ""}>{doing(job)}</span>
              </li>
            ))}
          </ul>
          <p className="text-[12px] text-muted-foreground">Hold on — this takes a few minutes. I'll continue here as soon as they finish.</p>
        </>
      )}
    </motion.div>
  );
}
