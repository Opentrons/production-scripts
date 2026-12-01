import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "@tanstack/react-router";
import { ChevronDown, ChevronRight } from "lucide-react";
import { Fragment, useEffect, useMemo, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import i18n from "../i18n";
import { Terminal, TerminalContent } from "@/components/ai-elements/terminal";
import { Breadcrumb, BreadcrumbItem, BreadcrumbLink, BreadcrumbList, BreadcrumbPage, BreadcrumbSeparator } from "@/components/ui/breadcrumb";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Banner, Chip, InfoScreen, StyledText, Tabs, Tag } from "@opentrons/components";
import { AskAgent, type AskTarget } from "../components/AskAgent";
import { CHIP, DriverBadge } from "../components/DriverBadge";
import { PageHeader } from "../components/PageHeader";
import { ProtocolDownload } from "../components/ProtocolDownload";
import { api } from "../lib/api";
import { commandLabel, duration, location, namers, words } from "../lib/commands";
import { wellWord } from "../lib/status";
import { localTime } from "../lib/time";
import { robotName } from "../lib/robot";
import type { RobotCommand, RobotError, RobotRunDetail } from "../lib/types";

const PAGE = 100;
const DOT: Record<string, string> = {
  succeeded: "bg-[var(--completed)]",
  failed: "bg-[var(--error)]",
  running: "bg-[var(--live)] animate-pulse",
  queued: "bg-[var(--idle)]",
};
type Tab = "overview" | "steps" | "errors" | "setup" | "driver" | "raw";
type Filter = "all" | "failed" | "notes";

function count(n: number, noun: "pipette" | "module"): string {
  if (noun === "pipette") return i18n.t(n === 1 ? "common.onePipette" : "common.pipettes", { count: n });
  return i18n.t(n === 1 ? "common.oneModule" : "common.modules", { count: n });
}

export function Section({ title, ask, children }: { title: string; ask?: ReactNode; children: ReactNode }) {
  return (
    <section className="rounded-lg border bg-card p-4">
      <div className="mb-3 flex items-center gap-2">
        <StyledText desktopStyle="bodyDefaultSemiBold" as="h3">{title}</StyledText>
        <span className="ml-auto">{ask}</span>
      </div>
      {children}
    </section>
  );
}

export function Stat({ label, value, tone }: { label: string; value: ReactNode; tone?: string }) {
  return (
    <div className="rounded-lg border bg-card px-4 py-3">
      <StyledText desktopStyle="captionRegular" className="text-muted-foreground">{label}</StyledText>
      <div className={`nums text-lg font-semibold ${tone || ""}`}>{value}</div>
    </div>
  );
}

export function ErrorCard({ error, extra, ask }: { error: RobotError; extra?: ReactNode; ask: ReactNode }) {
  const { t } = useTranslation();
  return (
    <div className="rounded-lg border border-[var(--error)]/40 bg-[color-mix(in_oklch,var(--error),transparent_94%)] p-3">
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          <StyledText desktopStyle="bodyDefaultSemiBold" className="text-error-text">
            {words(error.errorType)}
            {error.errorCode && <span className="ml-2 font-mono text-xs font-normal">{t("common.code", { code: error.errorCode })}</span>}
          </StyledText>
          {error.detail && <p className="mt-1 break-words text-sm">{error.detail}</p>}
          {(error.wrappedErrors || []).map((inner, index) => (
            <p key={index} className="mt-1 border-l-2 border-[var(--error)]/40 pl-2 text-xs text-muted-foreground">
              {words(inner.errorType)}: {inner.detail}
            </p>
          ))}
          <StyledText desktopStyle="captionRegular" className="nums mt-1 text-muted-foreground">
            {error.createdAt && localTime(error.createdAt)}
            {extra}
          </StyledText>
        </div>
        {ask}
      </div>
    </div>
  );
}

export function RobotRunPage() {
  const { robot, runId } = useParams({ strict: false }) as { robot: string; runId: string };
  return <RobotRunView robot={robot} runId={runId} />;
}

export function Segmented<T extends string>({ value, options, onChange }: { value: T; options: Array<[T, string]>; onChange: (value: T) => void }) {
  return (
    <div className="inline-flex flex-wrap rounded-lg bg-muted p-[3px]">
      {options.map(([id, text]) => (
        <button
          key={id}
          type="button"
          onClick={() => onChange(id)}
          className={`rounded-md px-2.5 py-1 text-sm ${value === id ? "bg-background font-semibold shadow-sm" : "text-muted-foreground"}`}
        >
          {text}
        </button>
      ))}
    </div>
  );
}

export function RobotRunView({ robot, runId, embedded = false }: { robot: string; runId: string; embedded?: boolean }) {
  const { t } = useTranslation();
  const detail = useQuery({
    queryKey: ["robot-run", robot, runId],
    queryFn: () => api.robotRun(robot, runId),
    refetchInterval: (query) => (query.state.data?.run.well === "live" ? 5000 : false),
  });
  const live = detail.data?.run.well === "live";
  const commands = useQuery({
    queryKey: ["robot-commands", robot, runId],
    queryFn: () => api.robotCommands(robot, runId),
    enabled: !!detail.data?.reachable,
    refetchInterval: live ? 5000 : false,
  });
  const [tab, setTab] = useState<Tab>("overview");
  const [filter, setFilter] = useState<Filter>("all");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(0);
  const [open, setOpen] = useState<number | null>(null);
  const [jumped, setJumped] = useState(false);
  const [scrollTo, setScrollTo] = useState<number | null>(null);

  const data = detail.data;
  const run = data?.run;
  const name = useMemo(() => (run ? namers(run) : null), [run]);
  const steps = useMemo(() => commands.data || [], [commands.data]);
  const failed = useMemo(() => steps.filter((step) => step.status === "failed"), [steps]);
  const shown = useMemo(() => {
    const needle = search.trim().toLowerCase();
    return steps.filter((step) => {
      if (filter === "failed" && step.status !== "failed") return false;
      if (filter === "notes" && !step.notes.length) return false;
      return !needle || (name && commandLabel(step, name).toLowerCase().includes(needle));
    });
  }, [steps, filter, search, name]);

  const jumpTo = (index: number) => {
    setTab("steps");
    setFilter("all");
    setSearch("");
    setPage(Math.floor(index / PAGE));
    setOpen(index);
    setScrollTo(index);
  };

  useEffect(() => {
    if (tab !== "steps" || scrollTo === null) return;
    document.getElementById(`step-${scrollTo}`)?.scrollIntoView({ block: "center" });
    setScrollTo(null);
  }, [tab, scrollTo]);

  useEffect(() => {
    if (jumped || !failed.length) return;
    setJumped(true);
    setPage(Math.floor(failed[0].index / PAGE));
    setOpen(failed[0].index);
    setScrollTo(failed[0].index);
  }, [failed, jumped]);

  if (detail.isLoading) return <div className={embedded ? "" : "p-6"}><Skeleton className="h-40 w-full" /></div>;
  if (detail.isError || !data || !run || !name) {
    return (
      <div className={embedded ? "" : "p-6"}>
        <Banner type="error">
          {detail.error?.message === "robot did not answer" ? t("robot.didNotAnswerCached", { name: robotName(robot) }) : t("robot.notFound")}
        </Banner>
      </div>
    );
  }

  const protocol = data.protocol?.name || run.protocolName || t("common.unknownProtocol");
  const subject = data.driver
    ? t("robot.withDriver", { robot: robotName(robot), id: run.id, protocol, driver: data.driver.run_id })
    : t("robot.byHand", { robot: robotName(robot), id: run.id, protocol });
  const label = (step: RobotCommand) => commandLabel(step, name);
  const stepAsk = (step: RobotCommand): AskTarget => ({
    area: t("robot.stepOf", { number: step.index + 1, total: steps.length, label: label(step) }),
    context: {
      step: { ...step, label: label(step) },
      before: steps.slice(Math.max(0, step.index - 3), step.index).map((s) => `${s.index + 1}. ${label(s)} [${s.status}]`),
      after: steps.slice(step.index + 1, step.index + 3).map((s) => `${s.index + 1}. ${label(s)} [${s.status}]`),
    },
  });
  const runErrors = run.errors || [];
  const stepErrors: Array<{ error: RobotError; step?: RobotCommand }> = failed.length
    ? failed.map((step) => ({ error: { ...step.error, createdAt: step.completedAt || undefined }, step }))
    : data.command_errors.map((error) => ({ error }));
  const errorCount = runErrors.length + stepErrors.length;
  const firstFailure = failed[0];
  const done = steps.filter((step) => step.status === "succeeded").length;
  const reached = steps.filter((step) => step.status !== "queued");
  const setup = {
    pipettes: run.pipettes || [],
    modules: run.modules || [],
    labware: (run.labware || []).map((item) => ({ name: item.displayName || words(item.loadName), loadName: item.loadName, where: location(item.location, name) })),
    liquids: run.liquids || [],
    parameters: run.runTimeParameters || [],
  };
  const overviewContext = {
    status: run.status,
    started: run.startedAt,
    completed: run.completedAt,
    duration: duration(run.startedAt, run.completedAt),
    steps: `${done} of ${steps.length} succeeded`,
    error_recovery_used: !!run.hasEverEnteredErrorRecovery,
    run_errors: runErrors,
    first_failed_step: firstFailure ? { number: firstFailure.index + 1, label: label(firstFailure), error: firstFailure.error } : null,
  };
  const pages = Math.max(1, Math.ceil(shown.length / PAGE));
  const pageRows = shown.slice(page * PAGE, page * PAGE + PAGE);
  const tabAsk: Record<Tab, AskTarget> = {
    overview: { area: t("robot.areaOverview"), context: overviewContext },
    steps:
      open !== null && steps[open]
        ? stepAsk(steps[open])
        : {
            area: t("robot.areaSteps", {
              filter: [
                filter === "all" ? t("robot.allSteps") : filter === "failed" ? t("robot.failedSteps") : t("robot.stepsWithNotes"),
                search ? t("robot.matching", { search }) : "",
              ].filter(Boolean).join(", "),
            }),
            context: { showing: `${shown.length} of ${steps.length}`, steps: pageRows.slice(0, 40).map((s) => `${s.index + 1}. ${label(s)} [${s.status}]`) },
          },
    errors: { area: t("robot.areaErrors"), context: { run_errors: runErrors, step_errors: stepErrors.map(({ error, step }) => ({ step: step && `${step.index + 1}. ${label(step)}`, error })) } },
    setup: { area: t("robot.areaSetup"), context: setup },
    driver: { area: t("robot.areaDriver"), context: data.driver || {} },
    raw: { area: t("robot.areaRaw"), context: run },
  };

  const tabs: Array<[Tab, string]> = [
    ["overview", t("common.overview")],
    ["steps", steps.length ? t("robot.stepsCount", { count: steps.length }) : t("common.steps")],
    ["errors", errorCount ? t("robot.errorsCount", { count: errorCount }) : t("common.errors")],
    ["setup", t("common.setup")],
    ...(data.driver && !embedded ? ([["driver", t("common.driver")]] as Array<[Tab, string]>) : []),
    ["raw", t("common.raw")],
  ];

  const download = data.protocol && <ProtocolDownload robot={robot} runId={run.id} />;
  const chips = (
    <>
      <Chip type={CHIP[run.well]} text={run.status ? words(run.status) : wellWord(run.well)} chipSize="small" background pulseIcon={live} hasIcon={live || run.well === "error"} />
      {run.hasEverEnteredErrorRecovery && <Chip type="warning" text={t("robot.errorRecoveryUsed")} chipSize="small" background />}
    </>
  );

  return (
    <div className={embedded ? "" : "h-full overflow-auto"}>
      {embedded ? (
        <div className="mb-4 flex flex-wrap items-center gap-2">
          <StyledText desktopStyle="bodyLargeSemiBold" as="h2" className="min-w-0 truncate">{protocol}</StyledText>
          {chips}
          <span className="nums text-sm text-muted-foreground">
            <span className="font-mono">{run.id.slice(0, 8)}</span> · {localTime(run.startedAt || run.createdAt)}
          </span>
          <span className="ml-auto flex items-center gap-2">
            <Link to="/runs/robot/$robot/$runId" params={{ robot, runId: run.id }} className="text-sm font-semibold text-primary">
              {t("robot.openFull")}
            </Link>
            {download}
            <AskAgent subject={subject} target={tabAsk[tab]} />
          </span>
        </div>
      ) : (
      <PageHeader
        title={protocol}
        help="protocolRun"
        subtitle={
          <>
            {robotName(robot)} · <span className="font-mono">{run.id.slice(0, 8)}</span> · <span className="nums">{localTime(run.startedAt || run.createdAt)}</span>
          </>
        }
        actions={
          <span className="flex items-center gap-2">
            {download}
            <AskAgent subject={subject} target={tabAsk[tab]} />
          </span>
        }
      >
        <Breadcrumb className="mb-2">
          <BreadcrumbList>
            <BreadcrumbItem>
              <BreadcrumbLink asChild>
                <Link to="/runs">{t("nav.runs")}</Link>
              </BreadcrumbLink>
            </BreadcrumbItem>
            <BreadcrumbSeparator />
            <BreadcrumbItem>
              <BreadcrumbPage>{robotName(robot)}</BreadcrumbPage>
            </BreadcrumbItem>
          </BreadcrumbList>
        </Breadcrumb>
        <div className="mb-2 flex flex-wrap items-center gap-2">
          {chips}
          {data.driver ? (
            <Link to="/runs/$runId" params={{ runId: data.driver.run_id }} className="rounded bg-muted px-1.5 py-0.5 text-[12px] font-semibold text-primary">
              {t("robot.driverLink", { id: data.driver.run_id.slice(0, 8) })}
            </Link>
          ) : (
            <span className="rounded bg-muted px-1.5 py-0.5 text-[12px] font-semibold text-muted-foreground">{t("robot.manual")}</span>
          )}
        </div>
      </PageHeader>
      )}

      <div className={embedded ? "grid gap-4" : "grid gap-4 px-6 py-5"}>
        {!data.reachable && (
          <Banner type="warning">{t("robot.didNotAnswer", { name: robotName(robot) })}</Banner>
        )}

        <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
          <Stat label={live ? t("common.runningFor") : t("common.duration")} value={duration(run.startedAt, run.completedAt)} />
          <Stat label={t("robot.stepsSucceeded")} value={commands.isLoading ? "…" : steps.length ? `${done} / ${steps.length}` : "—"} />
          <Stat label={t("common.errors")} value={errorCount} tone={errorCount ? "text-error-text" : ""} />
          <Stat label={t("robot.errorRecovery")} value={run.hasEverEnteredErrorRecovery ? t("common.used") : t("common.notUsed")} tone={run.hasEverEnteredErrorRecovery ? "text-[var(--recovered-text)]" : ""} />
        </div>

        {embedded ? (
          <Segmented value={tab} options={tabs} onChange={setTab} />
        ) : (
          <Tabs tabs={tabs.map(([id, text]) => ({ text, isActive: tab === id, onClick: () => setTab(id) }))} />
        )}

        {tab === "overview" && (
          <div className="grid gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
            <div className="grid content-start gap-4">
              <Section title={errorCount ? t("run.whatWrong") : t("run.outcome")} ask={<AskAgent compact subject={subject} target={tabAsk.overview} />}>
                {!errorCount ? (
                  <StyledText desktopStyle="bodyDefaultRegular" className="text-muted-foreground">
                    {live ? t("run.runningClean") : steps.length ? t("robot.cleanWithSteps", { status: wellWord(run.well), count: steps.length }) : t("robot.clean", { status: wellWord(run.well) })}
                  </StyledText>
                ) : (
                  <div className="grid gap-2">
                    {runErrors.slice(0, 2).map((error, index) => (
                      <ErrorCard key={error.id || index} error={error} ask={null} />
                    ))}
                    {firstFailure && (
                      <ErrorCard
                        error={{ ...firstFailure.error, createdAt: firstFailure.completedAt || undefined }}
                        extra={<> · {t("robot.stepLine", { number: firstFailure.index + 1, label: label(firstFailure) })}</>}
                        ask={
                          <Button size="xs" variant="outline" onClick={() => jumpTo(firstFailure.index)}>
                            {t("robot.seeStep")}
                          </Button>
                        }
                      />
                    )}
                    {!firstFailure && !runErrors.length && stepErrors[0] && <ErrorCard error={stepErrors[0].error} ask={null} />}
                  </div>
                )}
              </Section>
              {steps.length > 0 && (
                <Section title={t("robot.latestSteps")} ask={<AskAgent compact subject={subject} target={{ area: t("robot.areaLatest"), context: reached.slice(-8).map((s) => `${s.index + 1}. ${label(s)} [${s.status}]`) }} />}>
                  <ol className="grid gap-1 text-sm">
                    {reached.slice(-6).map((step) => (
                      <li key={step.id} className="flex items-center gap-2">
                        <span className={`size-2 shrink-0 rounded-full ${DOT[step.status] || DOT.queued}`} aria-label={step.status} />
                        <button type="button" className="nums w-12 shrink-0 text-left text-muted-foreground hover:text-primary" onClick={() => jumpTo(step.index)}>
                          {step.index + 1}
                        </button>
                        <span className="truncate">{label(step)}</span>
                      </li>
                    ))}
                  </ol>
                </Section>
              )}
            </div>
            <div className="grid content-start gap-4">
              <Section title={t("common.timeline")} ask={<AskAgent compact subject={subject} target={{ area: t("robot.areaTimeline"), context: { created: run.createdAt, started: run.startedAt, completed: run.completedAt, actions: run.actions } }} />}>
                <ol className="grid gap-2 text-sm">
                  {[
                    [t("common.created"), run.createdAt],
                    ...(run.actions || []).map((action) => [words(action.actionType), action.createdAt]),
                    ...(run.completedAt ? [[t("common.ended"), run.completedAt]] : []),
                  ].map(([what, when], index) => (
                    <li key={index} className="flex justify-between gap-3">
                      <span>{what}</span>
                      <span className="nums text-muted-foreground">{localTime(when)}</span>
                    </li>
                  ))}
                </ol>
              </Section>
              <Section title={t("common.protocol")}>
                <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
                  <dt className="text-muted-foreground">{t("common.name")}</dt>
                  <dd className="break-words">{protocol}</dd>
                  {data.protocol?.files[0] && (
                    <>
                      <dt className="text-muted-foreground">{t("common.file")}</dt>
                      <dd className="break-all font-mono text-xs">{data.protocol.files[0]}</dd>
                    </>
                  )}
                  {typeof data.protocol?.metadata.author === "string" && (
                    <>
                      <dt className="text-muted-foreground">{t("common.author")}</dt>
                      <dd>{data.protocol.metadata.author}</dd>
                    </>
                  )}
                  <dt className="text-muted-foreground">{t("common.setup")}</dt>
                  <dd>
                    {count(setup.pipettes.length, "pipette")} · {count(setup.modules.length, "module")} · {t("common.labwareCount", { count: setup.labware.length })}
                  </dd>
                </dl>
                {setup.parameters.length > 0 && (
                  <div className="mt-3 border-t pt-3">
                    <StyledText desktopStyle="captionSemiBold" className="text-muted-foreground">{t("robot.runtimeParameters")}</StyledText>
                    <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
                      {setup.parameters.map((param) => (
                        <Fragment key={param.variableName || param.displayName}>
                          <dt className="text-muted-foreground">{param.displayName}</dt>
                          <dd className="font-mono text-xs">{String(param.value)}</dd>
                        </Fragment>
                      ))}
                    </dl>
                  </div>
                )}
              </Section>
            </div>
          </div>
        )}

        {tab === "steps" && (
          <div className="grid gap-3">
            <div className="flex flex-wrap items-center gap-2">
              <div className="inline-flex rounded-lg bg-muted p-[3px]">
                {(
                  [
                    ["all", t("common.all")],
                    ["failed", t("robot.failedCount", { count: failed.length })],
                    ["notes", t("robot.withNotes")],
                  ] as Array<[Filter, string]>
                ).map(([id, text]) => (
                  <button
                    key={id}
                    type="button"
                    onClick={() => {
                      setFilter(id);
                      setPage(0);
                    }}
                    className={`rounded-md px-2.5 py-1 text-sm ${filter === id ? "bg-background font-semibold shadow-sm" : "text-muted-foreground"}`}
                  >
                    {text}
                  </button>
                ))}
              </div>
              <Input
                value={search}
                onChange={(event) => {
                  setSearch(event.target.value);
                  setPage(0);
                }}
                placeholder={t("robot.search")}
                className="max-w-72 bg-card"
              />
              {firstFailure && (
                <Button variant="outline" size="sm" onClick={() => jumpTo(firstFailure.index)}>
                  {t("robot.jumpFailure")}
                </Button>
              )}
              <StyledText desktopStyle="captionRegular" className="nums ml-auto text-muted-foreground">
                {t("robot.shownSteps", { shown: shown.length, total: steps.length })}
              </StyledText>
            </div>
            {commands.isLoading && <Skeleton className="h-60 w-full" />}
            {commands.isError && <Banner type="warning">{t("robot.didNotSendSteps", { name: robotName(robot) })}</Banner>}
            {!commands.isLoading && !shown.length && <InfoScreen content={steps.length ? t("robot.noMatch") : t("robot.noSteps")} backgroundColor="var(--white)" />}
            {pageRows.length > 0 && (
              <div className="overflow-hidden rounded-lg border bg-card">
                <table className="w-full text-sm">
                  <thead className="border-b text-left text-[12px] font-semibold text-muted-foreground">
                    <tr>
                      <th className="w-16 px-3 py-2">#</th>
                      <th className="px-3 py-2">{t("robot.step")}</th>
                      <th className="w-32 px-3 py-2">{t("common.started")}</th>
                      <th className="w-24 px-3 py-2">{t("robot.took")}</th>
                      <th className="w-10" />
                    </tr>
                  </thead>
                  <tbody>
                    {pageRows.map((step) => {
                      const expanded = open === step.index;
                      return (
                        <Fragment key={step.id}>
                          <tr
                            id={`step-${step.index}`}
                            className={`cursor-pointer border-b last:border-0 hover:bg-muted/50 ${step.status === "failed" ? "bg-[color-mix(in_oklch,var(--error),transparent_94%)]" : ""}`}
                            onClick={() => setOpen(expanded ? null : step.index)}
                          >
                            <td className="nums px-3 py-1.5 text-muted-foreground">
                              <span className="inline-flex items-center gap-1.5">
                                {expanded ? <ChevronDown className="size-3" /> : <ChevronRight className="size-3" />}
                                {step.index + 1}
                              </span>
                            </td>
                            <td className="px-3 py-1.5">
                              <span className="flex items-center gap-2">
                                <span className={`size-2 shrink-0 rounded-full ${DOT[step.status] || DOT.queued}`} title={words(step.status)} />
                                <span className={step.status === "failed" ? "font-semibold text-error-text" : ""}>{label(step)}</span>
                                {step.notes.length > 0 && <Tag type="default" text={step.notes.length === 1 ? t("common.oneNote", { count: step.notes.length }) : t("common.notes", { count: step.notes.length })} />}
                                {step.intent === "fixit" && <Tag type="default" text={t("common.recovery")} />}
                              </span>
                            </td>
                            <td className="nums px-3 py-1.5 text-muted-foreground">{step.startedAt ? new Date(step.startedAt).toLocaleTimeString(i18n.language) : "—"}</td>
                            <td className="nums px-3 py-1.5 text-muted-foreground">{step.completedAt || step.status === "running" ? duration(step.startedAt, step.completedAt) : "—"}</td>
                            <td className="px-1">
                              <AskAgent compact subject={subject} target={stepAsk(step)} />
                            </td>
                          </tr>
                          {expanded && (
                            <tr className="border-b bg-muted/30">
                              <td />
                              <td colSpan={4} className="px-3 py-3">
                                <div className="grid gap-2">
                                  {step.error && <ErrorCard error={step.error} ask={null} />}
                                  {step.notes.map((note, index) => (
                                    <p key={index} className="text-sm">
                                      <span className="font-semibold">{words(note.noteKind)}:</span> {note.longMessage || note.shortMessage}
                                    </p>
                                  ))}
                                  <pre className="max-h-60 overflow-auto rounded bg-card p-2 font-mono text-xs">{JSON.stringify(step.params, null, 2)}</pre>
                                </div>
                              </td>
                            </tr>
                          )}
                        </Fragment>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
            {pages > 1 && (
              <div className="flex items-center justify-end gap-2">
                <Button variant="outline" size="sm" disabled={page === 0} onClick={() => setPage(page - 1)}>
                  {t("common.previous")}
                </Button>
                <StyledText desktopStyle="captionRegular" className="nums text-muted-foreground">
                  {t("common.pageOf", { page: page + 1, pages })}
                </StyledText>
                <Button variant="outline" size="sm" disabled={page >= pages - 1} onClick={() => setPage(page + 1)}>
                  {t("common.next")}
                </Button>
              </div>
            )}
          </div>
        )}

        {tab === "errors" && (
          <div className="grid gap-4">
            {!errorCount && <InfoScreen content={t("robot.noErrors")} backgroundColor="var(--white)" />}
            {runErrors.length > 0 && (
              <Section title={t("robot.runErrors")}>
                <div className="grid gap-2">
                  {runErrors.map((error, index) => (
                    <ErrorCard key={error.id || index} error={error} ask={<AskAgent compact subject={subject} target={{ area: t("robot.areaRunError", { type: words(error.errorType) }), context: error }} />} />
                  ))}
                </div>
              </Section>
            )}
            {stepErrors.length > 0 && (
              <Section title={t("robot.stepErrors")}>
                <div className="grid gap-2">
                  {stepErrors.map(({ error, step }, index) => (
                    <ErrorCard
                      key={step?.id || error.id || index}
                      error={error}
                      extra={step && <> · {t("robot.stepLine", { number: step.index + 1, label: label(step) })}</>}
                      ask={
                        <span className="flex gap-1">
                          {step && (
                            <Button size="xs" variant="outline" onClick={() => jumpTo(step.index)}>
                              {t("robot.seeStep")}
                            </Button>
                          )}
                          <AskAgent compact subject={subject} target={step ? stepAsk(step) : { area: t("robot.areaStepError", { type: words(error.errorType) }), context: error }} />
                        </span>
                      }
                    />
                  ))}
                </div>
              </Section>
            )}
          </div>
        )}

        {tab === "setup" && (
          <div className="grid gap-4 lg:grid-cols-2">
            <Section title={t("robot.pipettes")} ask={<AskAgent compact subject={subject} target={{ area: t("robot.areaPipettes"), context: setup.pipettes }} />}>
              {setup.pipettes.length ? (
                <ul className="grid gap-1 text-sm">
                  {setup.pipettes.map((pipette) => (
                    <li key={pipette.id} className="flex justify-between gap-3">
                      <span>{words(pipette.pipetteName)}</span>
                      <span className="text-muted-foreground">{t("common.mount", { mount: words(pipette.mount) })}</span>
                    </li>
                  ))}
                </ul>
              ) : (
                <StyledText desktopStyle="bodyDefaultRegular" className="text-muted-foreground">{t("common.noneLoaded")}</StyledText>
              )}
            </Section>
            <Section title={t("robot.modules")} ask={<AskAgent compact subject={subject} target={{ area: t("robot.areaModules"), context: setup.modules }} />}>
              {setup.modules.length ? (
                <ul className="grid gap-1 text-sm">
                  {setup.modules.map((module) => (
                    <li key={module.id} className="flex justify-between gap-3">
                      <span>{words(module.model)}</span>
                      <span className="text-muted-foreground">
                        {module.location?.slotName ? t("common.slot", { slot: module.location.slotName }) : ""}
                        {module.serialNumber && <span className="ml-2 font-mono text-xs">{module.serialNumber}</span>}
                      </span>
                    </li>
                  ))}
                </ul>
              ) : (
                <StyledText desktopStyle="bodyDefaultRegular" className="text-muted-foreground">{t("common.noneLoaded")}</StyledText>
              )}
            </Section>
            <div className="lg:col-span-2">
              <Section title={t("robot.labware", { count: setup.labware.length })} ask={<AskAgent compact subject={subject} target={{ area: t("robot.areaLabware"), context: setup.labware }} />}>
                {setup.labware.length ? (
                  <table className="w-full text-sm">
                    <thead className="text-left text-[12px] font-semibold text-muted-foreground">
                      <tr>
                        <th className="py-1">{t("common.name")}</th>
                        <th className="py-1">{t("robot.where")}</th>
                        <th className="py-1">{t("robot.loadName")}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {setup.labware.map((item, index) => (
                        <tr key={index} className="border-t">
                          <td className="py-1.5">{item.name}</td>
                          <td className="py-1.5 text-muted-foreground">{item.where}</td>
                          <td className="py-1.5 font-mono text-xs text-muted-foreground">{item.loadName}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                ) : (
                  <StyledText desktopStyle="bodyDefaultRegular" className="text-muted-foreground">{t("common.noneLoaded")}</StyledText>
                )}
              </Section>
            </div>
            {setup.liquids.length > 0 && (
              <Section title={t("robot.liquids")} ask={<AskAgent compact subject={subject} target={{ area: t("robot.areaLiquids"), context: setup.liquids }} />}>
                <ul className="grid gap-1 text-sm">
                  {setup.liquids.map((liquid) => (
                    <li key={liquid.id}>
                      <span className="font-semibold">{liquid.displayName}</span>
                      {liquid.description && <span className="text-muted-foreground"> · {liquid.description}</span>}
                    </li>
                  ))}
                </ul>
              </Section>
            )}
            <Section title={t("robot.offsets")}>
              <StyledText desktopStyle="bodyDefaultRegular">
                {run.labwareOffsets?.length ? t("robot.offsetsApplied", { count: run.labwareOffsets.length }) : t("robot.noOffsets")}
              </StyledText>
            </Section>
          </div>
        )}

        {tab === "driver" && data.driver && <DriverPanel driver={data.driver} subject={subject} />}

        {tab === "raw" && (
          <pre className="max-h-[70vh] overflow-auto rounded-lg border bg-card p-4 font-mono text-xs">{JSON.stringify(run, null, 2)}</pre>
        )}
      </div>
    </div>
  );
}

function DriverPanel({ driver, subject }: { driver: NonNullable<RobotRunDetail["driver"]>; subject: string }) {
  const { t } = useTranslation();
  const stdout = useQuery({ queryKey: ["stdout", driver.run_id], queryFn: () => api.stdout(driver.run_id) });
  return (
    <div className="grid gap-4">
      <Section title={t("robot.abrDriver")} ask={<AskAgent compact subject={subject} target={{ area: t("robot.areaDriver"), context: { ...driver, tickets: stdout.data?.tickets, output_tail: stdout.data?.text.split("\n").slice(-30).join("\n") } }} />}>
        <div className="flex flex-wrap items-center gap-3 text-sm">
          <DriverBadge status={driver.status} runId={driver.run_id} started={driver.started_at} />
          <span className="font-mono">{driver.script_id}</span>
          <span className="nums text-muted-foreground">
            {localTime(driver.started_at)} → {driver.finished_at ? localTime(driver.finished_at) : t("common.stillGoing")}
          </span>
          <Link to="/runs/$runId" params={{ runId: driver.run_id }} className="ml-auto font-semibold text-primary">
            {t("robot.openDriver")}
          </Link>
        </div>
        {driver.error_excerpt && <p className="mt-2 text-sm text-error-text">{driver.error_excerpt}</p>}
        {!!stdout.data?.tickets.length && (
          <div className="mt-3 flex flex-wrap gap-2">
            {stdout.data.tickets.map((key) => (
              <a key={key} href={`https://opentrons.atlassian.net/browse/${key}`} target="_blank" rel="noreferrer">
                <Tag type="interactive" text={key} iconName="open-in-new" iconPosition="right" />
              </a>
            ))}
          </div>
        )}
      </Section>
      <Terminal output={stdout.data?.text || t("robot.noDriverOutput")} className="max-h-[50vh]">
        <TerminalContent />
      </Terminal>
    </div>
  );
}
