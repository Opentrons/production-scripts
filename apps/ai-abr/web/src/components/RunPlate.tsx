import { HoverCard, HoverCardContent, HoverCardTrigger } from "@/components/ui/hover-card";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import type { ProtocolRun } from "../lib/types";
import { localTime } from "../lib/time";
import { wellWord } from "../lib/status";
import { RunWell, wellLabel } from "./RunWell";

function isReverse(name: string | null | undefined): boolean {
  return !!name && name.trim().toLowerCase().startsWith("reverse");
}

export function plateWells(runs: ProtocolRun[], count: number): Array<ProtocolRun | null> {
  const ordered = [...runs].reverse().slice(-count);
  const pad = Array.from({ length: Math.max(0, count - ordered.length) }, () => null);
  return [...pad, ...ordered];
}

export function RunPlate({
  robot,
  runs,
  count = 12,
  size = 20,
}: {
  robot: string;
  runs: ProtocolRun[];
  count?: number;
  size?: number;
}) {
  const { t } = useTranslation();
  const wells = plateWells(runs, count);
  const [focus, setFocus] = useState(0);
  const [hover, setHover] = useState<number | null>(null);
  const shown = hover ?? focus;
  const current = wells[shown];

  function move(event: React.KeyboardEvent) {
    const cols = Math.min(count, 12);
    let next = focus;
    if (event.key === "ArrowRight") next = Math.min(count - 1, focus + 1);
    if (event.key === "ArrowLeft") next = Math.max(0, focus - 1);
    if (event.key === "ArrowDown") next = Math.min(count - 1, focus + cols);
    if (event.key === "ArrowUp") next = Math.max(0, focus - cols);
    if (next !== focus) {
      event.preventDefault();
      setFocus(next);
    }
  }

  return (
    <div className="relative w-max">
      <div
        role="grid"
        aria-label={t("shell.protocolRuns", { robot })}
        className="flex flex-nowrap gap-0.5 max-lg:gap-0"
        tabIndex={0}
        onKeyDown={move}
      >
        {wells.map((run, index) => {
          const status = run?.status || "unknown";
          const when = localTime(run?.completedAt || run?.startedAt || run?.createdAt);
          const label = wellLabel(robot, run?.protocolName, status, when);
          return (
            <HoverCard key={run?.id || `pad-${index}`}>
              <HoverCardTrigger asChild>
                <button
                  type="button"
                  role="gridcell"
                  aria-label={label}
                  className="rounded-full p-0.5 max-lg:p-2"
                  onMouseEnter={() => setHover(index)}
                  onMouseLeave={() => setHover(null)}
                  onFocus={() => setFocus(index)}
                >
                  <RunWell
                    status={status}
                    reverse={isReverse(run?.protocolName)}
                    notch={!!run?.error_notch || status === "error"}
                    label={label}
                    size={size}
                  />
                </button>
              </HoverCardTrigger>
              <HoverCardContent className="w-64 text-[13px] leading-[18px]">
                <div className="font-medium">{run?.protocolName || t("common.unknownProtocol")}</div>
                <div>{wellWord(status)}</div>
                <div className="nums text-muted-foreground">{when}</div>
              </HoverCardContent>
            </HoverCard>
          );
        })}
      </div>
      <p className="mt-1 h-4 w-0 min-w-full truncate text-[12px] leading-4 text-muted-foreground" title={current?.protocolName || undefined}>
        {current ? (
          <>
            {current.protocolName || t("common.unknownProtocol")} · {wellWord(current.status || "unknown")} ·{" "}
            <span className="nums">{localTime(current.completedAt || current.startedAt || current.createdAt)}</span>
          </>
        ) : (
          "\u00a0"
        )}
      </p>
    </div>
  );
}
