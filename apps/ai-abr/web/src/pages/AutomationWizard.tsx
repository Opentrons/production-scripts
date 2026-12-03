import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useBlocker, useNavigate, useParams, useSearch } from "@tanstack/react-router";
import { toast } from "sonner";
import { CheckIcon } from "lucide-react";
import { Banner, PrimaryButton, SecondaryButton, StyledText } from "@opentrons/components";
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
import { Breadcrumb, BreadcrumbItem, BreadcrumbLink, BreadcrumbList, BreadcrumbPage, BreadcrumbSeparator } from "@/components/ui/breadcrumb";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { DriverBadge } from "../components/DriverBadge";
import { FeatureHelp } from "../components/FeatureHelp";
import { PageHeader } from "../components/PageHeader";
import { api } from "../lib/api";
import { STEPS, type Step } from "../lib/automation-steps";
import type { HelpTopic } from "../lib/help";
import { robotName } from "../lib/robot";
import {
  type Repeat,
  type Schedule,
  REPEATS,
  WEEK,
  dayLabel,
  describe,
  fromCron,
  nextRun,
  periodLabel,
  presetDays,
  repeatFor,
  scheduleValid,
  toCron,
  twelveHour,
} from "../lib/schedule";
import { localTime, zoneName } from "../lib/time";
import type { Automation, AutomationDraft, DriverMode, DriverStart, RtpValue, RtpValues, RuntimeParameter } from "../lib/types";
import { useSession } from "../session";
import { START_LABEL, STARTS, names, valueCount } from "./Automations";

const STEP_LABEL = {
  robots: "automations.stepRobots",
  run: "automations.stepRun",
  when: "automations.stepWhen",
  parameters: "automations.stepParameters",
  review: "automations.stepReview",
} as const;
const START_HELP = {
  forward: "automations.startForwardHelp",
  reverse: "automations.startReverseHelp",
  next: "automations.startNextHelp",
  resume: "automations.startResumeHelp",
} as const;
const HOURS = Array.from({ length: 24 }, (_, hour) => hour);
const TWELVE_HOURS = [...HOURS.slice(1, 12), 0];
const MINUTES = Array.from({ length: 12 }, (_, i) => i * 5);
const MONTH_DAYS = Array.from({ length: 31 }, (_, i) => i + 1);

/** name null means the user has not typed one, so the suggested name is used. */
type State = {
  name: string | null;
  robots: string[];
  mode: DriverMode;
  start: DriverStart;
  rtp: RtpValues;
  scheduleOn: boolean;
  schedule: Schedule;
  releaseOn: boolean;
  release_robots: string[];
  enabled: boolean;
};

function stateOf(automation?: Automation): State {
  if (!automation) {
    return { name: null, robots: [], mode: "24/7", start: "forward", rtp: {}, scheduleOn: true, schedule: fromCron(null), releaseOn: false, release_robots: [], enabled: true };
  }
  const { name, robots, mode, start, rtp, cron, release_robots, enabled } = automation;
  return { name, robots, mode, start, rtp, scheduleOn: !!cron, schedule: fromCron(cron), releaseOn: release_robots.length > 0, release_robots, enabled };
}

function draftOf(state: State, suggested: string): AutomationDraft {
  const { robots } = state;
  return {
    name: (state.name ?? suggested).trim(),
    robots,
    mode: state.mode,
    start: state.start,
    rtp: Object.fromEntries(Object.entries(state.rtp).filter(([robot]) => robots.includes(robot))),
    cron: state.scheduleOn ? toCron(state.schedule) : null,
    release_robots: state.releaseOn ? state.release_robots.filter((robot) => robots.includes(robot)) : [],
    enabled: state.enabled,
  };
}

export function AutomationWizardPage() {
  const { t } = useTranslation();
  const { user } = useSession();
  const role = user?.role || "manager";
  const canEdit = role === "developer" || role === "operator" || role === "admin";
  const { automationId } = useParams({ strict: false });
  const automations = useQuery({ queryKey: ["automations"], queryFn: api.automations, enabled: !!automationId });
  const found = automations.data?.find((item) => item.automation_id === automationId);

  let problem: React.ReactNode = null;
  if (!canEdit) problem = <Banner type="warning">{t("automations.noAccess")}</Banner>;
  else if (automationId && automations.isLoading) problem = <Skeleton className="h-64 w-full" />;
  else if (automationId && automations.isError) problem = <Banner type="error">{t("automations.loadError")}</Banner>;
  else if (automationId && !found) problem = <Banner type="error">{t("automations.notFound")}</Banner>;
  if (problem) {
    return (
      <div className="h-full overflow-auto">
        <WizardHeader editing={!!automationId} />
        <div className="mx-auto grid max-w-3xl gap-3 px-4 py-5 md:px-6">
          {problem}
          <Link to="/automations" className="text-sm text-primary hover:underline">{t("automations.backToList")}</Link>
        </div>
      </div>
    );
  }
  return <Wizard key={automationId || "new"} automation={found} />;
}

function WizardHeader({ editing, subtitle }: { editing: boolean; subtitle?: string }) {
  const { t } = useTranslation();
  const title = editing ? t("automations.editTitle") : t("automations.newTitle");
  return (
    <PageHeader title={title} subtitle={subtitle} help="automations">
      <Breadcrumb className="mb-2">
        <BreadcrumbList>
          <BreadcrumbItem>
            <BreadcrumbLink asChild>
              <Link to="/automations">{t("nav.automations")}</Link>
            </BreadcrumbLink>
          </BreadcrumbItem>
          <BreadcrumbSeparator />
          <BreadcrumbItem>
            <BreadcrumbPage>{title}</BreadcrumbPage>
          </BreadcrumbItem>
        </BreadcrumbList>
      </Breadcrumb>
    </PageHeader>
  );
}

function Wizard({ automation }: { automation?: Automation }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const client = useQueryClient();
  const search: { step?: Step } = useSearch({ strict: false });
  const [initial] = useState(() => stateOf(automation));
  const [state, setState] = useState(initial);
  const [saving, setSaving] = useState(false);
  const leaving = useRef(false);
  const set = (patch: Partial<State>) => setState((current) => ({ ...current, ...patch }));

  const suggested = suggestName(state, t);
  const dirty = JSON.stringify(state) !== JSON.stringify(initial);
  const blocker = useBlocker({
    shouldBlockFn: ({ current, next }) => dirty && !leaving.current && current.pathname !== next.pathname,
    enableBeforeUnload: () => dirty && !leaving.current,
    withResolver: true,
  });

  const problems: Record<Step, string | null> = {
    robots: state.robots.length ? null : t("automations.needRobot"),
    run: null,
    when: !state.scheduleOn || scheduleValid(state.schedule)
      ? state.releaseOn && !state.release_robots.some((robot) => state.robots.includes(robot)) ? t("automations.needReleaseRobot") : null
      : state.schedule.repeat === "custom" ? t("automations.needCron") : t("automations.needDay"),
    parameters: null,
    review: (state.name ?? suggested).trim() ? null : t("automations.needName"),
  };
  const firstProblem = STEPS.findIndex((step) => problems[step]);
  const reachable = firstProblem === -1 ? STEPS.length - 1 : firstProblem;
  const index = Math.min(STEPS.indexOf(search.step || (automation ? "review" : "robots")), reachable);
  const step = STEPS[index];
  const last = index === STEPS.length - 1;

  function go(next: Step) {
    if (automation) void navigate({ to: "/automations/$automationId/edit", params: { automationId: automation.automation_id }, search: { step: next } });
    else void navigate({ to: "/automations/new", search: { step: next } });
  }

  function save() {
    setSaving(true);
    api
      .saveAutomation(draftOf(state, suggested), automation?.automation_id)
      .then((saved) => {
        toast(t("automations.saved", { name: saved.name }));
        void client.invalidateQueries({ queryKey: ["automations"] });
        leaving.current = true;
        void navigate({ to: "/automations" });
      })
      .catch((error: Error) => toast.error(t("automations.couldNot", { message: error.message })))
      .finally(() => setSaving(false));
  }

  return (
    <div className="flex h-full flex-col">
      <WizardHeader editing={!!automation} subtitle={automation?.name} />
      <div className="min-h-0 flex-1 overflow-auto">
        <div className="mx-auto grid max-w-3xl gap-5 px-4 py-5 md:px-6">
          <Stepper current={index} reachable={reachable} onPick={go} />
          <section className="grid gap-5 rounded-lg bg-card p-4 md:p-6" aria-labelledby="wizard-step-title">
            {step === "robots" && <RobotsStep state={state} set={set} />}
            {step === "run" && <RunStep state={state} set={set} />}
            {step === "when" && <WhenStep state={state} set={set} />}
            {step === "parameters" && <ParametersStep state={state} set={set} />}
            {step === "review" && <ReviewStep state={state} set={set} suggested={suggested} editing={!!automation} onChange={go} />}
          </section>
        </div>
      </div>
      <footer className="border-t bg-card px-4 py-3 md:px-6">
        <div className="mx-auto flex max-w-3xl flex-wrap items-center gap-2">
          <SecondaryButton type="button" onClick={() => void navigate({ to: "/automations" })}>{t("common.cancel")}</SecondaryButton>
          <StyledText desktopStyle="captionRegular" className="min-w-0 flex-1 text-right text-muted-foreground" aria-live="polite">
            {problems[step]}
          </StyledText>
          {index > 0 && <SecondaryButton type="button" onClick={() => go(STEPS[index - 1])}>{t("automations.back")}</SecondaryButton>}
          {last ? (
            <PrimaryButton type="button" disabled={firstProblem !== -1 || saving} onClick={save}>
              {saving ? t("automations.saving") : automation ? t("automations.saveChanges") : t("automations.create")}
            </PrimaryButton>
          ) : (
            <PrimaryButton type="button" disabled={!!problems[step]} onClick={() => go(STEPS[index + 1])}>{t("automations.continue")}</PrimaryButton>
          )}
        </div>
      </footer>
      <AlertDialog open={blocker.status === "blocked"} onOpenChange={(open) => !open && blocker.reset?.()}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{automation ? t("automations.discardChangesTitle") : t("automations.discardTitle")}</AlertDialogTitle>
            <AlertDialogDescription>{t("automations.discardBody")}</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{t("automations.keepEditing")}</AlertDialogCancel>
            <AlertDialogAction variant="destructive" onClick={() => blocker.proceed?.()}>{t("automations.discard")}</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}

function suggestName(state: State, t: (key: string, options?: Record<string, unknown>) => string): string {
  const when = state.scheduleOn && scheduleValid(state.schedule) ? describe(state.schedule) : state.releaseOn ? t("automations.nameRelease") : t("automations.nameManual");
  return state.robots.length ? `${when} · ${t("automations.robotCount", { count: state.robots.length })}` : when;
}

function Stepper({ current, reachable, onPick }: { current: number; reachable: number; onPick: (step: Step) => void }) {
  const { t } = useTranslation();
  return (
    <nav aria-label={t("automations.steps")}>
      <StyledText desktopStyle="captionSemiBold" className="mb-2 text-muted-foreground sm:hidden">
        {t("automations.stepOf", { current: current + 1, total: STEPS.length })} · {t(STEP_LABEL[STEPS[current]])}
      </StyledText>
      <ol className="flex items-center gap-1 sm:gap-2">
        {STEPS.map((step, i) => {
          const done = i < current;
          const here = i === current;
          return (
            <li key={step} className="flex min-w-0 flex-1 items-center gap-1 sm:gap-2 last:flex-none">
              <button
                type="button"
                disabled={i > reachable || here}
                onClick={() => onPick(step)}
                aria-current={here ? "step" : undefined}
                aria-label={t(STEP_LABEL[step])}
                className="flex min-w-0 items-center gap-2 rounded-full py-1 pr-1 text-sm enabled:hover:text-primary disabled:cursor-default"
              >
                <span
                  className={[
                    "grid size-7 shrink-0 place-items-center rounded-full text-xs font-semibold",
                    here ? "bg-primary text-primary-foreground" : done ? "bg-primary/15 text-primary" : "bg-muted text-muted-foreground",
                  ].join(" ")}
                >
                  {done ? <CheckIcon className="size-4" /> : i + 1}
                </span>
                <span className={["hidden truncate sm:inline", here ? "font-semibold" : i > reachable ? "text-muted-foreground" : ""].join(" ")}>
                  {t(STEP_LABEL[step])}
                </span>
              </button>
              {i < STEPS.length - 1 && <span className={["h-px min-w-3 flex-1", done ? "bg-primary" : "bg-border"].join(" ")} />}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}

type StepProps = { state: State; set: (patch: Partial<State>) => void };

function StepTitle({ title, help, topic }: { title: string; help?: string; topic?: HelpTopic }) {
  return (
    <header className="grid gap-1">
      <div className="flex items-center gap-1.5">
        <StyledText desktopStyle="headingSmallBold" as="h2" id="wizard-step-title">{title}</StyledText>
        {topic && <FeatureHelp topic={topic} />}
      </div>
      {help && <StyledText desktopStyle="bodyDefaultRegular" className="text-muted-foreground">{help}</StyledText>}
    </header>
  );
}

export function Field({ label, help, children }: { label: string; help?: string; children: React.ReactNode }) {
  return (
    <div className="grid gap-1.5">
      <StyledText desktopStyle="bodyDefaultSemiBold">{label}</StyledText>
      {children}
      {help && <StyledText desktopStyle="captionRegular" className="text-muted-foreground">{help}</StyledText>}
    </div>
  );
}

export function Check({ checked, onChange, children }: { checked: boolean; onChange: (checked: boolean) => void; children: React.ReactNode }) {
  return (
    <label className="flex min-h-8 cursor-pointer items-center gap-2 text-sm">
      <input type="checkbox" className="size-4 accent-primary" checked={checked} onChange={(event) => onChange(event.target.checked)} />
      {children}
    </label>
  );
}

function RobotsStep({ state, set }: StepProps) {
  const { t } = useTranslation();
  const fleet = useQuery({ queryKey: ["fleet"], queryFn: api.fleet });
  const drivers = (fleet.data || []).flatMap((robot) => robot.drivers.map((driver) => ({ driver, robot })));
  const order = (robots: string[]) => drivers.map((item) => item.driver).filter((driver) => robots.includes(driver));

  function toggle(driver: string, on: boolean) {
    const robots = order(on ? [...state.robots, driver] : state.robots.filter((item) => item !== driver));
    set({ robots, ...(on && state.releaseOn && { release_robots: [...state.release_robots, driver] }) });
  }

  const all = drivers.length > 0 && drivers.every((item) => state.robots.includes(item.driver));
  return (
    <>
      <StepTitle title={t("automations.robotsTitle")} help={t("automations.robotsHelp")} />
      {fleet.isLoading && <Skeleton className="h-32 w-full" />}
      {fleet.isError && <Banner type="error">{t("automations.fleetError")}</Banner>}
      {fleet.data && drivers.length === 0 && <StyledText desktopStyle="bodyDefaultRegular" className="text-muted-foreground">{t("automations.noRobots")}</StyledText>}
      {drivers.length > 0 && (
        <div className="grid gap-2">
          <div className="flex items-center justify-between">
            <StyledText desktopStyle="captionRegular" className="text-muted-foreground">{t("automations.robotsPicked", { count: state.robots.length, total: drivers.length })}</StyledText>
            <button
              type="button"
              className="text-sm text-primary hover:underline"
              onClick={() => set(all ? { robots: [] } : { robots: drivers.map((item) => item.driver), ...(state.releaseOn && { release_robots: drivers.map((item) => item.driver) }) })}
            >
              {all ? t("automations.clearAll") : t("automations.selectAll")}
            </button>
          </div>
          <div className="grid gap-2 sm:grid-cols-2">
            {drivers.map(({ driver, robot }) => {
              const on = state.robots.includes(driver);
              const status = robot.active_driver?.status || robot.last_finished?.status;
              return (
                <label
                  key={driver}
                  className={[
                    "flex cursor-pointer items-center gap-3 rounded-lg border p-3 transition-colors",
                    on ? "border-primary bg-primary/5" : "hover:bg-muted",
                  ].join(" ")}
                >
                  <input type="checkbox" className="size-4 accent-primary" checked={on} onChange={(event) => toggle(driver, event.target.checked)} />
                  <span className="grid min-w-0 flex-1">
                    <StyledText desktopStyle="bodyDefaultSemiBold" className="truncate">{robot.driver_names?.[driver] ?? robotName(driver)}</StyledText>
                    {!robot.reachable && <StyledText desktopStyle="captionRegular" className="text-muted-foreground">{t("automations.offline")}</StyledText>}
                  </span>
                  <DriverBadge status={status} runId={robot.active_driver?.run_id || robot.last_finished?.run_id} started={robot.active_driver?.started_at} />
                </label>
              );
            })}
          </div>
        </div>
      )}
    </>
  );
}

function RunStep({ state, set }: StepProps) {
  const { t } = useTranslation();
  return (
    <>
      <StepTitle title={t("automations.runTitle")} help={t("automations.runHelp")} />
      <Field label={t("automations.shift")} help={state.mode === "24/7" ? t("automations.shiftAllDayHelp") : t("automations.shiftTwelveHelp")}>
        <Select value={state.mode} onValueChange={(value) => set({ mode: value as DriverMode })}>
          <SelectTrigger className="w-full bg-card sm:w-72" aria-label={t("automations.shift")}>
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="24/7">{t("fleet.allDay")}</SelectItem>
            <SelectItem value="12/7">{t("fleet.twelveHours")}</SelectItem>
          </SelectContent>
        </Select>
      </Field>
      <Field label={t("automations.start")} help={t(START_HELP[state.start])}>
        <Select value={state.start} onValueChange={(value) => set({ start: value as DriverStart })}>
          <SelectTrigger className="w-full bg-card sm:w-96" aria-label={t("automations.start")}>
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {STARTS.map((start) => (
              <SelectItem key={start} value={start}>{t(START_LABEL[start])}</SelectItem>
            ))}
          </SelectContent>
        </Select>
      </Field>
    </>
  );
}

function WhenStep({ state, set }: StepProps) {
  const { t } = useTranslation();
  const { schedule } = state;
  const setSchedule = (patch: Partial<Schedule>) => set({ schedule: { ...schedule, ...patch } });
  const minutes = MINUTES.includes(schedule.minute) ? MINUTES : [...MINUTES, schedule.minute].sort((a, b) => a - b);
  const next = state.scheduleOn ? nextRun(schedule) : null;
  const twelve = twelveHour();
  const pm = schedule.hour >= 12;

  function pickRepeat(repeat: Repeat) {
    const days = presetDays(repeat);
    if (repeat === "custom") setSchedule({ repeat, cron: toCron(schedule) });
    else setSchedule({ repeat, ...(days && { days }), ...(repeat === "days" && !schedule.days.length && { days: [1] }) });
  }

  function toggleDay(day: number, on: boolean) {
    const days = on ? [...schedule.days, day] : schedule.days.filter((item) => item !== day);
    setSchedule({ days, repeat: days.length ? repeatFor(days) : "days" });
  }

  return (
    <>
      <StepTitle title={t("automations.whenTitle")} help={t("automations.whenHelp")} topic="release" />
      <div className="grid gap-3 rounded-lg border p-4">
        <Check checked={state.scheduleOn} onChange={(on) => set({ scheduleOn: on })}>
          <StyledText desktopStyle="bodyDefaultSemiBold">{t("automations.onSchedule")}</StyledText>
        </Check>
        {state.scheduleOn && (
          <div className="grid gap-4 sm:pl-6">
            <Field label={t("automations.repeat")}>
              <Select value={schedule.repeat} onValueChange={(value) => pickRepeat(value as Repeat)}>
                <SelectTrigger className="w-full bg-card sm:w-56" aria-label={t("automations.repeat")}>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {REPEATS.map((repeat) => (
                    <SelectItem key={repeat} value={repeat}>{t(`automations.repeat_${repeat}`)}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Field>

            {schedule.repeat === "custom" ? (
              <Field label={t("automations.cron")} help={t("automations.cronHelp", { zone: zoneName() })}>
                <Input value={schedule.cron} placeholder="0 8 * * 1-5" aria-label={t("automations.cron")} onChange={(event) => setSchedule({ cron: event.target.value })} className="bg-card font-mono sm:w-72" />
              </Field>
            ) : (
              <>
                {schedule.repeat === "monthly" ? (
                  <Field label={t("automations.monthDay")} help={schedule.monthDay > 28 ? t("automations.monthDayHelp") : undefined}>
                    <Select value={String(schedule.monthDay)} onValueChange={(value) => setSchedule({ monthDay: Number(value) })}>
                      <SelectTrigger className="w-32 bg-card" aria-label={t("automations.monthDay")}>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        {MONTH_DAYS.map((day) => (
                          <SelectItem key={day} value={String(day)}>{day}</SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </Field>
                ) : (
                  <Field label={t("automations.days")}>
                    <div className="grid grid-cols-4 gap-x-4 sm:grid-cols-7">
                      {WEEK.map((day) => (
                        <Check key={day} checked={schedule.days.includes(day)} onChange={(on) => toggleDay(day, on)}>
                          <span title={dayLabel(day, "long")}>{dayLabel(day)}</span>
                        </Check>
                      ))}
                    </div>
                  </Field>
                )}
                <Field label={t("automations.time")} help={t("automations.zone", { zone: zoneName() })}>
                  <div className="flex items-center gap-2">
                    <Select
                      value={String(twelve ? schedule.hour % 12 : schedule.hour)}
                      onValueChange={(value) => setSchedule({ hour: twelve ? (Number(value) % 12) + (pm ? 12 : 0) : Number(value) })}
                    >
                      <SelectTrigger className="nums w-20 bg-card" aria-label={t("automations.hour")}>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        {(twelve ? TWELVE_HOURS : HOURS).map((hour) => (
                          <SelectItem key={hour} value={String(hour)}>{twelve ? hour || 12 : String(hour).padStart(2, "0")}</SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                    <span aria-hidden>:</span>
                    <Select value={String(schedule.minute)} onValueChange={(value) => setSchedule({ minute: Number(value) })}>
                      <SelectTrigger className="nums w-20 bg-card" aria-label={t("automations.minute")}>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        {minutes.map((minute) => (
                          <SelectItem key={minute} value={String(minute)}>{String(minute).padStart(2, "0")}</SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                    {twelve && (
                      <Select value={pm ? "pm" : "am"} onValueChange={(value) => setSchedule({ hour: (schedule.hour % 12) + (value === "pm" ? 12 : 0) })}>
                        <SelectTrigger className="w-20 bg-card" aria-label={t("automations.period")}>
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="am">{periodLabel(false)}</SelectItem>
                          <SelectItem value="pm">{periodLabel(true)}</SelectItem>
                        </SelectContent>
                      </Select>
                    )}
                  </div>
                </Field>
              </>
            )}

            {scheduleValid(schedule) && (
              <div className="rounded-md bg-primary/5 px-3 py-2" aria-live="polite">
                <StyledText desktopStyle="bodyDefaultSemiBold">{describe(schedule)}</StyledText>
                {next && <StyledText desktopStyle="captionRegular" className="nums text-muted-foreground">{t("automations.scheduleNext", { when: localTime(next.toISOString()) })}</StyledText>}
              </div>
            )}
          </div>
        )}
      </div>

      <div className="grid gap-3 rounded-lg border p-4">
        <Check
          checked={state.releaseOn}
          onChange={(on) => set({ releaseOn: on, ...(on && !state.release_robots.length && { release_robots: state.robots }) })}
        >
          <StyledText desktopStyle="bodyDefaultSemiBold">{t("automations.releaseToggle")}</StyledText>
        </Check>
        <StyledText desktopStyle="captionRegular" className="text-muted-foreground sm:pl-6">{t("automations.releaseHelp")}</StyledText>
        {state.releaseOn && (
          <Field label={t("automations.releaseRobots")}>
            <div className="grid grid-cols-2 gap-x-4 sm:grid-cols-3 sm:pl-6">
              {state.robots.map((robot) => (
                <Check
                  key={robot}
                  checked={state.release_robots.includes(robot)}
                  onChange={(on) => set({ release_robots: on ? [...state.release_robots, robot] : state.release_robots.filter((item) => item !== robot) })}
                >
                  {robotName(robot)}
                </Check>
              ))}
            </div>
          </Field>
        )}
      </div>

      {!state.scheduleOn && !state.releaseOn && (
        <Banner type="informing">{t("automations.manualOnly")}</Banner>
      )}
    </>
  );
}

function ParametersStep({ state, set }: StepProps) {
  const { t } = useTranslation();
  function setValue(robot: string, protocol: string, name: string, value: RtpValue | undefined) {
    const values = { ...state.rtp[robot]?.[protocol] };
    if (value === undefined) delete values[name];
    else values[name] = value;
    set({ rtp: { ...state.rtp, [robot]: { ...state.rtp[robot], [protocol]: values } } });
  }
  return (
    <>
      <StepTitle title={t("automations.parametersTitle")} help={t("automations.parametersHelp")} topic="parameters" />
      <div className="grid gap-2">
        {state.robots.map((robot) => (
          <RobotParameters key={robot} robot={robot} values={state.rtp[robot] || {}} onChange={(protocol, name, value) => setValue(robot, protocol, name, value)} />
        ))}
      </div>
    </>
  );
}

function ReviewStep({ state, set, suggested, editing, onChange }: StepProps & { suggested: string; editing: boolean; onChange: (step: Step) => void }) {
  const { t } = useTranslation();
  const next = state.scheduleOn ? nextRun(state.schedule) : null;
  const releaseRobots = state.release_robots.filter((robot) => state.robots.includes(robot));
  const count = valueCount({ rtp: state.rtp });
  const when = [
    state.scheduleOn ? describe(state.schedule) : t("automations.noScheduleShort"),
    next && t("automations.scheduleNext", { when: localTime(next.toISOString()) }),
    state.releaseOn && t("automations.releaseSummary", { robots: names(releaseRobots) }),
  ].filter(Boolean);
  return (
    <>
      <StepTitle title={t("automations.reviewTitle")} help={editing ? t("automations.editReviewHelp") : t("automations.reviewHelp")} />
      <label className="grid gap-1.5">
        <StyledText desktopStyle="bodyDefaultSemiBold">{t("automations.name")}</StyledText>
        <Input value={state.name ?? suggested} placeholder={t("automations.namePlaceholder")} onChange={(event) => set({ name: event.target.value })} className="bg-card" />
        {state.name === null && <StyledText desktopStyle="captionRegular" className="text-muted-foreground">{t("automations.nameSuggested")}</StyledText>}
      </label>
      <dl className="grid divide-y rounded-lg border">
        <Summary label={t("automations.stepRobots")} onChange={() => onChange("robots")}>{names(state.robots)}</Summary>
        <Summary label={t("automations.stepRun")} onChange={() => onChange("run")}>
          {state.mode === "24/7" ? t("fleet.allDay") : t("fleet.twelveHours")}
          <br />
          {t(START_LABEL[state.start])}
        </Summary>
        <Summary label={t("automations.stepWhen")} onChange={() => onChange("when")}>
          {when.map((line, i) => (
            <span key={i} className="block">{line}</span>
          ))}
        </Summary>
        <Summary label={t("automations.stepParameters")} onChange={() => onChange("parameters")}>
          {count ? t("automations.values", { count }) : t("automations.valuesNone")}
        </Summary>
      </dl>
      <div className="grid gap-1">
        <Check checked={state.enabled} onChange={(enabled) => set({ enabled })}>
          <StyledText desktopStyle="bodyDefaultSemiBold">{t("automations.turnOn")}</StyledText>
        </Check>
        <StyledText desktopStyle="captionRegular" className="pl-6 text-muted-foreground">{t("automations.turnOnHelp")}</StyledText>
      </div>
    </>
  );
}

function Summary({ label, onChange, children }: { label: string; onChange: () => void; children: React.ReactNode }) {
  const { t } = useTranslation();
  return (
    <div className="flex items-start gap-3 px-4 py-3">
      <dt className="w-32 shrink-0">
        <StyledText desktopStyle="captionSemiBold" className="text-muted-foreground">{label}</StyledText>
      </dt>
      <dd className="min-w-0 flex-1 text-sm">{children}</dd>
      <button type="button" className="text-sm text-primary hover:underline" onClick={onChange} aria-label={`${t("automations.change")} ${label}`}>
        {t("automations.change")}
      </button>
    </div>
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
    <details className="rounded-lg border px-3 py-2" open>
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
export function Parameter({ param, value, onChange }: { param: RuntimeParameter; value: RtpValue | undefined; onChange: (value: RtpValue | undefined) => void }) {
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
