import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Chip, StyledText } from "@opentrons/components";
import { api } from "../lib/api";
import { words } from "../lib/commands";
import i18n from "../i18n";
import { localTime } from "../lib/time";
import type { WellStatus } from "../lib/types";

const CHIP: Record<WellStatus, "info" | "error" | "warning" | "success" | "neutral"> = {
  live: "info",
  error: "error",
  recovered: "warning",
  completed: "success",
  idle: "neutral",
  unknown: "neutral",
};

export function RobotLive({ robot, ip }: { robot: string; ip: string }) {
  const { t } = useTranslation();
  const live = useQuery({
    queryKey: ["robot-live", robot],
    queryFn: () => api.robotLive(robot),
    refetchInterval: (query) => (query.state.data?.run?.status === "live" ? 2000 : 5000),
  });
  const data = live.data;
  const run = data?.run;
  const step = run?.step;
  const updated = data?.fetched_at ? new Date(data.fetched_at).toLocaleTimeString(i18n.language) : "";

  return (
    <section aria-label={t("robot.status")} className="mt-4 rounded-lg border bg-card p-4">
      <div className="flex items-center gap-2">
        <span className={`size-2 rounded-full ${data?.reachable ? "animate-pulse bg-[var(--green-50)]" : "bg-[var(--grey-40)]"}`} aria-hidden />
        <StyledText desktopStyle="bodyDefaultSemiBold" as="h3">{t("robot.liveFrom")}</StyledText>
        <StyledText desktopStyle="captionRegular" className="ml-auto text-muted-foreground nums" aria-live="polite">
          {live.isPending ? t("robot.connecting") : updated && t("robot.updated", { time: updated })}
        </StyledText>
      </div>

      {live.isError && <StyledText desktopStyle="bodyDefaultRegular" className="mt-2 text-error-text">{t("robot.couldNotAsk")}</StyledText>}
      {data && !data.reachable && (
        <StyledText desktopStyle="bodyDefaultRegular" className="mt-2 text-muted-foreground">
          {t("robot.noAnswer", { ip })}
        </StyledText>
      )}

      {data?.reachable && (
        <>
          <StyledText desktopStyle="captionRegular" className="mt-1 block text-muted-foreground">
            {[data.name, data.model, data.software && t("robot.software", { version: data.software })].filter(Boolean).join(" · ")}
          </StyledText>
          {!run ? (
            <StyledText desktopStyle="bodyDefaultRegular" className="mt-3 block text-muted-foreground">{t("robot.noProtocolRuns")}</StyledText>
          ) : (
            <div className="mt-3 grid gap-2">
              <div className="flex items-start justify-between gap-3">
                <span className="min-w-0 flex-1 line-clamp-2 break-words" title={run.protocolName || undefined}>
                  <StyledText desktopStyle="bodyDefaultSemiBold" as="span">{run.protocolName || t("common.unknownProtocol")}</StyledText>
                </span>
                <span className="shrink-0">
                  <Chip type={CHIP[run.status]} text={words(run.robotStatus)} chipSize="small" background pulseIcon={run.status === "live"} hasIcon={run.status === "live" || run.status === "error"} />
                </span>
              </div>
              <StyledText desktopStyle="captionRegular" className="text-muted-foreground nums">
                {run.startedAt ? t("robot.startedAt", { time: localTime(run.startedAt) }) : t("robot.createdAt", { time: localTime(run.createdAt) })}
                {run.completedAt && ` · ${t("robot.endedAt", { time: localTime(run.completedAt) })}`}
              </StyledText>
              {step && (
                <div className="grid gap-1">
                  <StyledText desktopStyle="captionSemiBold" className="nums">
                    {step.total ? t("robot.stepIndexOf", { index: step.index, total: step.total }) : t("robot.stepIndex", { index: step.index })}
                    {step.command && ` · ${words(step.command)}`}
                  </StyledText>
                  {step.total ? (
                    <div className="h-1.5 overflow-hidden rounded-full bg-secondary" role="progressbar" aria-valuemin={0} aria-valuemax={step.total} aria-valuenow={step.index}>
                      <div className="h-full bg-primary transition-[width] duration-500" style={{ width: `${Math.min(100, (step.index / step.total) * 100)}%` }} />
                    </div>
                  ) : null}
                </div>
              )}
              {run.status === "error" && run.errors?.[0] && (
                <StyledText desktopStyle="captionRegular" className="text-error-text">{run.errors[0].detail || run.errors[0].errorType}</StyledText>
              )}
            </div>
          )}
        </>
      )}
    </section>
  );
}
