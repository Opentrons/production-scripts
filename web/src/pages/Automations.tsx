import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useQuery, useQueryClient } from "@tanstack/react-query";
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
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { PageHeader } from "../components/PageHeader";
import { api } from "../lib/api";
import { robotName } from "../lib/robot";
import { localTime, zoneName } from "../lib/time";
import type { Automation, AutomationDraft, DriverMode, DriverStart, RtpValue, RuntimeParameter } from "../lib/types";
import { useSession } from "../session";

const PRESETS = [
  { label: "automations.presetWeekdays", cron: "0 8 * * 1-5" },
  { label: "automations.presetDaily", cron: "0 8 * * *" },
  { label: "automations.presetMonday", cron: "0 8 * * 1" },
];
const STARTS: DriverStart[] = ["forward", "reverse", "next", "resume"];
const START_LABEL = { forward: "automations.startForward", reverse: "automations.startReverse", next: "automations.startNext", resume: "automations.startResume" } as const;
const BLANK: AutomationDraft = { name: "", robots: [], mode: "24/7", start: "forward", rtp: {}, cron: "0 8 * * 1-5", release_robots: [], enabled: true };

function draftOf(automation: Automation): AutomationDraft {
  const { name, robots, mode, start, rtp, cron, release_robots, enabled } = automation;
  return { name, robots, mode, start, rtp, cron, release_robots, enabled };
}

function names(robots: string[]): string {
  return robots.map(robotName).join(", ");
}

function valueCount(automation: AutomationDraft): number {
  return Object.values(automation.rtp).reduce(
    (sum, protocols) => sum + Object.values(protocols).reduce((n, values) => n + Object.keys(values).length, 0),
    0,
  );
}

export function AutomationsPage() {
  const { t } = useTranslation();
  const { user } = useSession();
  const client = useQueryClient();
  const role = user?.role || "manager";
  const canEdit = role === "developer" || role === "operator" || role === "admin";
  const automations = useQuery({ queryKey: ["automations"], queryFn: api.automations, refetchInterval: 30_000 });
  const [editing, setEditing] = useState<{ id?: string; draft: AutomationDraft } | null>(null);
  const [deleting, setDeleting] = useState<Automation | null>(null);
  const refresh = () => void client.invalidateQueries({ queryKey: ["automations"] });

  function save(draft: AutomationDraft, id?: string) {
    return api
      .saveAutomation(draft, id)
      .then((saved) => {
        toast(t("automations.saved", { name: saved.name }));
        refresh();
        return true;
      })
      .catch((error: Error) => {
        toast.error(t("automations.couldNot", { message: error.message }));
        return false;
      });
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
        actions={canEdit && <PrimaryButton onClick={() => setEditing({ draft: BLANK })}>{t("automations.new")}</PrimaryButton>}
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
                  ? [automation.cron, automation.next_run ? t("automations.nextRun", { when: localTime(automation.next_run) }) : ""].filter(Boolean).join(" · ")
                  : t("automations.noSchedule")}
              </StyledText>
              {automation.release_robots.length > 0 && (
                <StyledText desktopStyle="captionRegular" className="text-muted-foreground">
                  {t("automations.releaseSummary", { robots: names(automation.release_robots) })} ·{" "}
                  {automation.release_tag ? t("automations.lastRelease", { tag: automation.release_tag }) : t("automations.releaseWaiting")}
                </StyledText>
              )}
              <StyledText desktopStyle="captionRegular" className="text-muted-foreground">
                {automation.mode} · {t(START_LABEL[automation.start])} ·{" "}
                {valueCount(automation) ? t("automations.values", { count: valueCount(automation) }) : t("automations.valuesNone")}
              </StyledText>
              {canEdit && (
                <div className="mt-1 flex flex-wrap gap-2">
                  <PrimaryButton onClick={() => runNow(automation)}>{t("automations.runNow")}</PrimaryButton>
                  <SecondaryButton onClick={() => setEditing({ id: automation.automation_id, draft: draftOf(automation) })}>{t("automations.edit")}</SecondaryButton>
                  <SecondaryButton onClick={() => void save({ ...draftOf(automation), enabled: !automation.enabled }, automation.automation_id)}>
                    {automation.enabled ? t("automations.pause") : t("automations.resume")}
                  </SecondaryButton>
                  <SecondaryButton isDangerous onClick={() => setDeleting(automation)}>{t("automations.delete")}</SecondaryButton>
                </div>
              )}
            </article>
          ))}
        </div>
      </div>
      <Sheet open={!!editing} onOpenChange={(open) => !open && setEditing(null)}>
        <SheetContent className="overflow-auto data-[side=right]:w-[min(100%,620px)] data-[side=right]:sm:max-w-[620px]">
          {editing && (
            <>
              <SheetHeader>
                <SheetTitle asChild>
                  <StyledText desktopStyle="headingSmallBold" as="h2">{editing.id ? t("automations.editTitle") : t("automations.newTitle")}</StyledText>
                </SheetTitle>
              </SheetHeader>
              <Editor initial={editing.draft} onSave={(draft) => void save(draft, editing.id).then((ok) => ok && setEditing(null))} onCancel={() => setEditing(null)} />
            </>
          )}
        </SheetContent>
      </Sheet>
      <AlertDialog open={!!deleting} onOpenChange={(open) => !open && setDeleting(null)}>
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

function Section({ title, help, children }: { title: string; help?: string; children: React.ReactNode }) {
  return (
    <fieldset className="grid gap-2 border-t pt-4">
      <legend className="sr-only">{title}</legend>
      <StyledText desktopStyle="bodyDefaultSemiBold" as="h3">{title}</StyledText>
      {help && <StyledText desktopStyle="captionRegular" className="text-muted-foreground">{help}</StyledText>}
      {children}
    </fieldset>
  );
}

function Check({ checked, onChange, children }: { checked: boolean; onChange: (checked: boolean) => void; children: React.ReactNode }) {
  return (
    <label className="flex min-h-8 cursor-pointer items-center gap-2 text-sm">
      <input type="checkbox" className="size-4 accent-primary" checked={checked} onChange={(event) => onChange(event.target.checked)} />
      {children}
    </label>
  );
}

function Editor({ initial, onSave, onCancel }: { initial: AutomationDraft; onSave: (draft: AutomationDraft) => void; onCancel: () => void }) {
  const { t } = useTranslation();
  const fleet = useQuery({ queryKey: ["fleet"], queryFn: api.fleet });
  const drivers = (fleet.data || []).flatMap((robot) => robot.drivers);
  const [draft, setDraft] = useState(initial);
  const [releaseOn, setReleaseOn] = useState(initial.release_robots.length > 0);
  const set = (patch: Partial<AutomationDraft>) => setDraft((current) => ({ ...current, ...patch }));

  function toggleRobot(robot: string, on: boolean) {
    const robots = on ? [...draft.robots, robot] : draft.robots.filter((item) => item !== robot);
    set({
      robots: drivers.filter((item) => robots.includes(item)),
      ...(on && releaseOn && { release_robots: [...draft.release_robots, robot] }),
    });
  }

  function setValue(robot: string, protocol: string, name: string, value: RtpValue | undefined) {
    const values = { ...draft.rtp[robot]?.[protocol] };
    if (value === undefined) delete values[name];
    else values[name] = value;
    set({ rtp: { ...draft.rtp, [robot]: { ...draft.rtp[robot], [protocol]: values } } });
  }

  function submit(event: React.FormEvent) {
    event.preventDefault();
    const robots = draft.robots;
    onSave({
      ...draft,
      cron: draft.cron?.trim() || null,
      rtp: Object.fromEntries(Object.entries(draft.rtp).filter(([robot]) => robots.includes(robot))),
      release_robots: releaseOn ? draft.release_robots.filter((robot) => robots.includes(robot)) : [],
    });
  }

  return (
    <form onSubmit={submit} className="grid gap-4 px-4 pb-6">
      <label className="grid gap-1">
        <StyledText desktopStyle="bodyDefaultSemiBold">{t("automations.name")}</StyledText>
        <Input required value={draft.name} placeholder={t("automations.namePlaceholder")} onChange={(event) => set({ name: event.target.value })} className="bg-card" />
      </label>

      <Section title={t("automations.pickRobots")}>
        <div className="grid grid-cols-2 gap-x-4 sm:grid-cols-3">
          {drivers.map((robot) => (
            <Check key={robot} checked={draft.robots.includes(robot)} onChange={(on) => toggleRobot(robot, on)}>
              {robotName(robot)}
            </Check>
          ))}
        </div>
      </Section>

      <Section title={t("automations.shift")}>
        <div className="flex flex-wrap gap-2">
          <Select value={draft.mode} onValueChange={(value) => set({ mode: value as DriverMode })}>
            <SelectTrigger className="w-56 bg-card" aria-label={t("automations.shift")}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="24/7">{t("fleet.allDay")}</SelectItem>
              <SelectItem value="12/7">{t("fleet.twelveHours")}</SelectItem>
            </SelectContent>
          </Select>
          <Select value={draft.start} onValueChange={(value) => set({ start: value as DriverStart })}>
            <SelectTrigger className="w-72 bg-card" aria-label={t("automations.start")}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {STARTS.map((start) => (
                <SelectItem key={start} value={start}>{t(START_LABEL[start])}</SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </Section>

      <Section title={t("automations.schedule")} help={t("automations.cronHelp", { zone: zoneName() })}>
        <Input value={draft.cron || ""} placeholder="0 8 * * 1-5" aria-label={t("automations.cron")} onChange={(event) => set({ cron: event.target.value })} className="bg-card font-mono" />
        <div className="flex flex-wrap gap-2">
          {PRESETS.map((preset) => (
            <button key={preset.cron} type="button" onClick={() => set({ cron: preset.cron })} className="rounded-full bg-secondary px-3 py-1 text-sm hover:bg-muted">
              {t(preset.label)}
            </button>
          ))}
          <button type="button" onClick={() => set({ cron: "" })} className="rounded-full bg-secondary px-3 py-1 text-sm hover:bg-muted">
            {t("automations.presetNone")}
          </button>
        </div>
      </Section>

      <Section title={t("automations.release")} help={t("automations.releaseHelp")}>
        <Check
          checked={releaseOn}
          onChange={(on) => {
            setReleaseOn(on);
            if (on && !draft.release_robots.length) set({ release_robots: draft.robots });
          }}
        >
          {t("automations.releaseToggle")}
        </Check>
        {releaseOn && (
          <div className="grid grid-cols-2 gap-x-4 pl-6 sm:grid-cols-3">
            {draft.robots.map((robot) => (
              <Check
                key={robot}
                checked={draft.release_robots.includes(robot)}
                onChange={(on) => set({ release_robots: on ? [...draft.release_robots, robot] : draft.release_robots.filter((item) => item !== robot) })}
              >
                {robotName(robot)}
              </Check>
            ))}
          </div>
        )}
      </Section>

      <Section title={t("automations.parameters")} help={t("automations.parametersHelp")}>
        {draft.robots.map((robot) => (
          <RobotParameters key={robot} robot={robot} values={draft.rtp[robot] || {}} onChange={(protocol, name, value) => setValue(robot, protocol, name, value)} />
        ))}
      </Section>

      <div className="flex gap-2 border-t pt-4">
        <PrimaryButton type="submit" disabled={!draft.name.trim() || !draft.robots.length}>{t("automations.save")}</PrimaryButton>
        <SecondaryButton type="button" onClick={onCancel}>{t("common.cancel")}</SecondaryButton>
      </div>
    </form>
  );
}

function RobotParameters({
  robot,
  values,
  onChange,
}: {
  robot: string;
  values: Record<string, Record<string, RtpValue>>;
  onChange: (protocol: string, name: string, value: RtpValue | undefined) => void;
}) {
  const { t } = useTranslation();
  const parameters = useQuery({ queryKey: ["parameters", robot], queryFn: () => api.driverParameters(robot), staleTime: 60_000, retry: false });
  return (
    <details className="rounded-lg bg-card px-3 py-2" open>
      <summary className="cursor-pointer font-semibold">{robotName(robot)}</summary>
      {parameters.isLoading && <StyledText desktopStyle="captionRegular" className="py-2 text-muted-foreground">{t("automations.loadingParameters", { robot: robotName(robot) })}</StyledText>}
      {parameters.isError && (
        <StyledText desktopStyle="captionRegular" className="py-2 text-error-text">
          {t("automations.parametersError", { robot: robotName(robot), message: (parameters.error as Error).message })}
        </StyledText>
      )}
      {(parameters.data || []).map((leg) => (
        <div key={leg.leg} className="grid gap-2 border-t py-2 first-of-type:border-t-0">
          <StyledText desktopStyle="captionSemiBold" className="text-muted-foreground">
            {t(`automations.${leg.leg}`)} · {leg.protocol}
          </StyledText>
          {leg.parameters === null && <StyledText desktopStyle="captionRegular" className="text-error-text">{t("automations.notOnRobot", { protocol: leg.protocol })}</StyledText>}
          {leg.parameters?.length === 0 && <StyledText desktopStyle="captionRegular" className="text-muted-foreground">{t("automations.noParameters")}</StyledText>}
          {leg.parameters?.map((param) => (
            <Parameter key={param.variableName} param={param} value={values[leg.protocol]?.[param.variableName]} onChange={(value) => onChange(leg.protocol, param.variableName, value)} />
          ))}
        </div>
      ))}
    </details>
  );
}

function shown(param: RuntimeParameter, value: RtpValue | undefined): string {
  const current = value ?? param.default;
  const choice = param.choices?.find((item) => item.value === current);
  return choice ? choice.displayName : String(current ?? "");
}

/** One parameter. Sends undefined when the value is back to the protocol default. */
function Parameter({ param, value, onChange }: { param: RuntimeParameter; value: RtpValue | undefined; onChange: (value: RtpValue | undefined) => void }) {
  const { t } = useTranslation();
  const current = value ?? param.default;
  const pick = (next: RtpValue) => onChange(next === param.default ? undefined : next);
  let control: React.ReactNode;
  if (param.type === "csv_file") {
    control = <StyledText desktopStyle="captionRegular" className="text-muted-foreground">{t("automations.csvFile", { file: param.file?.name || "—" })}</StyledText>;
  } else if (param.type === "bool") {
    control = (
      <Check checked={Boolean(current)} onChange={pick}>
        {current ? t("automations.on") : t("automations.off")}
      </Check>
    );
  } else if (param.choices?.length) {
    const index = param.choices.findIndex((item) => item.value === current);
    control = (
      <Select value={String(index)} onValueChange={(next) => pick(param.choices![Number(next)].value)}>
        <SelectTrigger className="w-48 bg-card" aria-label={param.displayName}>
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {param.choices.map((choice, i) => (
            <SelectItem key={i} value={String(i)}>{choice.displayName}</SelectItem>
          ))}
        </SelectContent>
      </Select>
    );
  } else if (param.type === "str") {
    control = <Input value={String(current ?? "")} aria-label={param.displayName} onChange={(event) => pick(event.target.value)} className="w-48 bg-card" />;
  } else {
    const int = param.type === "int";
    control = (
      <span className="flex items-center gap-2">
        <Input
          type="number"
          className="nums w-32 bg-card"
          aria-label={param.displayName}
          min={param.min}
          max={param.max}
          step={int ? 1 : "any"}
          defaultValue={String(current ?? "")}
          key={String(value === undefined)}
          onBlur={(event) => {
            if (event.target.value === "") return pick(param.default as RtpValue);
            let next = Number(event.target.value);
            if (Number.isNaN(next)) return;
            if (int) next = Math.round(next);
            if (param.min !== undefined) next = Math.max(param.min, next);
            if (param.max !== undefined) next = Math.min(param.max, next);
            event.target.value = String(next);
            pick(next);
          }}
        />
        {param.suffix && <span className="text-sm text-muted-foreground">{param.suffix}</span>}
      </span>
    );
  }
  return (
    <div className="grid gap-1 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center sm:gap-3">
      <div className="min-w-0">
        <StyledText desktopStyle="bodyDefaultRegular" className={value !== undefined ? "font-semibold" : undefined}>
          {param.displayName}
          {value !== undefined && <span className="ml-2 text-[12px] text-primary">{t("automations.changed")}</span>}
        </StyledText>
        <StyledText desktopStyle="captionRegular" className="text-muted-foreground">
          {[param.description, param.type !== "csv_file" ? t("automations.default", { value: shown(param, undefined) }) : ""].filter(Boolean).join(" · ")}
          {param.min !== undefined && param.max !== undefined && ` · ${param.min}–${param.max}`}
        </StyledText>
      </div>
      <span className="flex items-center gap-2">
        {control}
        {value !== undefined && (
          <button type="button" className="text-sm text-primary hover:underline" onClick={() => onChange(undefined)}>
            {t("automations.reset")}
          </button>
        )}
      </span>
    </div>
  );
}
