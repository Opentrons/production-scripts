import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { toast } from "sonner";
import { Banner, Chip, InfoScreen, PrimaryButton, SecondaryButton, StyledText } from "@opentrons/components";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { PageHeader } from "../components/PageHeader";
import { api } from "../lib/api";
import { robotName } from "../lib/robot";
import { describeCron } from "../lib/schedule";
import { localTime } from "../lib/time";
import type { Automation, AutomationDraft, DriverStart, RtpValues } from "../lib/types";
import { useSession } from "../session";

export const STARTS: DriverStart[] = ["forward", "reverse", "next", "resume"];
export const START_LABEL = { forward: "automations.startForward", reverse: "automations.startReverse", next: "automations.startNext", resume: "automations.startResume" } as const;

function draftOf(automation: Automation): AutomationDraft {
  const { name, robots, mode, start, rtp, cron, release_robots, enabled } = automation;
  return { name, robots, mode, start, rtp, cron, release_robots, enabled };
}

export function names(robots: string[]): string {
  return robots.map(robotName).join(", ");
}

export function valueCount({ rtp }: { rtp: RtpValues }): number {
  return Object.values(rtp).reduce(
    (sum, protocols) => sum + Object.values(protocols).reduce((n, values) => n + Object.keys(values).length, 0),
    0,
  );
}

export function AutomationsPage() {
  const { t } = useTranslation();
  const { user } = useSession();
  const client = useQueryClient();
  const navigate = useNavigate();
  const role = user?.role || "manager";
  const canEdit = role === "developer" || role === "operator" || role === "admin";
  const automations = useQuery({ queryKey: ["automations"], queryFn: api.automations, refetchInterval: 30_000 });
  const [deleting, setDeleting] = useState<Automation | null>(null);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const refresh = () => void client.invalidateQueries({ queryKey: ["automations"] });

  function save(draft: AutomationDraft, id?: string) {
    return api
      .saveAutomation(draft, id)
      .then((saved) => {
        toast(t("automations.saved", { name: saved.name }));
        refresh();
      })
      .catch((error: Error) => toast.error(t("automations.couldNot", { message: error.message })));
  }

  function runNow(automation: Automation) {
    void api
      .runAutomation(automation.automation_id)
      .then(({ started }) => {
        const ran = Object.keys(started).filter((robot) => started[robot]);
        const skipped = Object.keys(started).filter((robot) => !started[robot]);
        if (ran.length) toast(t("automations.started", { robots: names(ran) }));
        if (skipped.length) toast(ran.length ? t("automations.skipped", { robots: names(skipped) }) : t("automations.nothingStarted"));
        refresh();
        void client.invalidateQueries({ queryKey: ["fleet"] });
      })
      .catch((error: Error) => toast.error(t("automations.couldNotRun", { message: error.message })));
  }

  return (
    <div className="h-full overflow-auto">
      <PageHeader
        title={t("automations.title")}
        subtitle={t("automations.subtitle")}
        help="automations"
        actions={canEdit && <PrimaryButton onClick={() => void navigate({ to: "/automations/new" })}>{t("automations.new")}</PrimaryButton>}
      />
      <div className="px-4 py-5 md:px-6">
        {automations.isError && <Banner type="error">{t("automations.loadError")}</Banner>}
        {automations.isLoading && <Skeleton className="h-32 w-full" />}
        {automations.data?.length === 0 && (
          <div className="overflow-hidden rounded-lg">
            <InfoScreen content={t("automations.empty")} subContent={t("automations.emptyHint")} backgroundColor="var(--white)" />
          </div>
        )}
        <div className="grid gap-3 lg:grid-cols-2">
          {(automations.data || []).map((automation) => (
            <article key={automation.automation_id} className="grid gap-2 rounded-lg bg-card p-4">
              <div className="flex items-start justify-between gap-3">
                <StyledText desktopStyle="bodyLargeSemiBold" as="h2" className="min-w-0 break-words">{automation.name}</StyledText>
                <Chip type={automation.enabled ? "success" : "neutral"} text={automation.enabled ? t("automations.enabled") : t("automations.paused")} chipSize="small" background />
              </div>
              <StyledText desktopStyle="bodyDefaultRegular">{names(automation.robots)}</StyledText>
              <StyledText desktopStyle="captionRegular" className="nums text-muted-foreground">
                {automation.cron
                  ? [describeCron(automation.cron), automation.next_run ? t("automations.nextRun", { when: localTime(automation.next_run) }) : ""].filter(Boolean).join(" · ")
                  : t("automations.noSchedule")}
              </StyledText>
              {automation.release_robots.length > 0 && (
                <StyledText desktopStyle="captionRegular" className="text-muted-foreground">
                  {t("automations.releaseSummary", { robots: names(automation.release_robots) })}
                  {automation.release_tag
                    ? ` · ${t("automations.lastRelease", { tag: automation.release_tag })}`
                    : automation.enabled
                      ? ` · ${t("automations.releaseWaiting")}`
                      : ""}
                </StyledText>
              )}
              <StyledText desktopStyle="captionRegular" className="text-muted-foreground">
                {automation.mode} · {t(START_LABEL[automation.start])} ·{" "}
                {valueCount(automation) ? t("automations.values", { count: valueCount(automation) }) : t("automations.valuesNone")}
              </StyledText>
              {canEdit && (
                <div className="mt-1 flex flex-wrap gap-2">
                  <PrimaryButton onClick={() => runNow(automation)}>{t("automations.runNow")}</PrimaryButton>
                  <SecondaryButton onClick={() => void navigate({ to: "/automations/$automationId/edit", params: { automationId: automation.automation_id } })}>
                    {t("automations.edit")}
                  </SecondaryButton>
                  <SecondaryButton onClick={() => void save({ ...draftOf(automation), enabled: !automation.enabled }, automation.automation_id)}>
                    {automation.enabled ? t("automations.pause") : t("automations.resume")}
                  </SecondaryButton>
                  <SecondaryButton
                    isDangerous
                    onClick={() => {
                      setDeleting(automation);
                      setDeleteOpen(true);
                    }}
                  >
                    {t("automations.delete")}
                  </SecondaryButton>
                </div>
              )}
            </article>
          ))}
        </div>
      </div>
      <AlertDialog open={deleteOpen} onOpenChange={setDeleteOpen}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t("automations.deleteTitle", { name: deleting?.name })}</AlertDialogTitle>
            <AlertDialogDescription>{t("automations.deleteBody")}</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{t("automations.keep")}</AlertDialogCancel>
            <AlertDialogAction
              variant="destructive"
              onClick={() =>
                deleting &&
                void api
                  .deleteAutomation(deleting.automation_id)
                  .then(() => {
                    toast(t("automations.deleted", { name: deleting.name }));
                    refresh();
                  })
                  .catch((error: Error) => toast.error(t("automations.couldNot", { message: error.message })))
              }
            >
              {t("automations.delete")}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
