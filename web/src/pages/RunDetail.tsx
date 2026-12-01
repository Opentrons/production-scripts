import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "@tanstack/react-router";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import i18n from "../i18n";
import { MessageResponse } from "@/components/ai-elements/message";
import { StackTrace, StackTraceActions, StackTraceContent, StackTraceCopyButton, StackTraceError, StackTraceErrorMessage, StackTraceExpandButton, StackTraceFrames, StackTraceHeader } from "@/components/ai-elements/stack-trace";
import { Terminal, TerminalContent } from "@/components/ai-elements/terminal";
import { Breadcrumb, BreadcrumbItem, BreadcrumbLink, BreadcrumbList, BreadcrumbPage, BreadcrumbSeparator } from "@/components/ui/breadcrumb";
import { Button } from "@/components/ui/button";
import { Banner, InfoScreen, ListItem, StyledText, Tabs, Tag } from "@opentrons/components";
import { AskAgent, type AskTarget } from "../components/AskAgent";
import { DriverBadge } from "../components/DriverBadge";
import { PageHeader } from "../components/PageHeader";
import { RobotLive } from "../components/RobotLive";
import { RunWell } from "../components/RunWell";
import { StopDriver } from "../components/StopDriver";
import { api } from "../lib/api";
import { duration, words } from "../lib/commands";
import { driverWord, wellWord } from "../lib/status";
import { localTime } from "../lib/time";
import { robotName } from "../lib/robot";
import type { ProtocolRun } from "../lib/types";
import { useSession } from "../session";
import { ErrorCard, RobotRunView, Section, Stat } from "./RobotRun";

const LIVE = new Set(["running", "queued"]);
const FAILED = new Set(["failed", "crashed", "timed_out"]);
type Tab = "overview" | "robot" | "timeline" | "output" | "errors" | "summaries" | "tickets";

function ago(iso: string | null | undefined): string {
  if (!iso) return "—";
  const seconds = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 1000));
  if (!Number.isFinite(seconds)) return "—";
  if (seconds < 60) return i18n.t("common.secondsAgo", { count: seconds });
  if (seconds < 3600) return i18n.t("common.minutesAgo", { count: Math.floor(seconds / 60) });
  return i18n.t("common.hoursAgo", { count: Math.floor(seconds / 3600) });
}

function params(text: string | null | undefined): Record<string, unknown> {
  try {
    const value = JSON.parse(text || "{}");
    return value && typeof value === "object" ? value : {};
  } catch {
    return {};
  }
}

export function RunDetailPage() {
  const { t } = useTranslation();
  const { runId } = useParams({ strict: false }) as { runId: string };
  const { user } = useSession();
  const client = useQueryClient();
  const canStop = user?.role === "operator" || user?.role === "admin";
  const run = useQuery({
    queryKey: ["run", runId],
    queryFn: () => api.run(runId),
    refetchInterval: (query) => (LIVE.has(query.state.data?.status || "") ? 5000 : false),
  });
  const live = LIVE.has(run.data?.status || "");
  const poll = live ? 5000 : false;
  const events = useQuery({ queryKey: ["events", runId], queryFn: () => api.events(runId), refetchInterval: poll });
  const stdout = useQuery({ queryKey: ["stdout", runId], queryFn: () => api.stdout(runId), refetchInterval: poll });
  const stderr = useQuery({ queryKey: ["stderr", runId], queryFn: () => api.stderr(runId), refetchInterval: poll });
  const driven = useQuery({ queryKey: ["driver-robot-runs", runId], queryFn: () => api.driverRobotRuns(runId), refetchInterval: poll });
  const robot = driven.data?.robot || "";
  const robotLive = useQuery({
    queryKey: ["robot-live", robot],
    queryFn: () => api.robotLive(robot),
    enabled: live && !!robot,
    refetchInterval: 3000,
  });
  const summaries = useQuery({
    queryKey: ["summaries", run.data?.script_id],
    queryFn: () => api.summaries(run.data?.script_id),
    enabled: !!run.data?.script_id,
  });
  const [tab, setTab] = useState<Tab>("overview");
  const [picked, setPicked] = useState<string | null>(null);
  const [summaryName, setSummaryName] = useState("");
  const summary = useQuery({ queryKey: ["summary", summaryName], queryFn: () => api.summary(summaryName), enabled: !!summaryName });
  const [, tick] = useState(0);

  useEffect(() => {
    if (!live) return;
    const timer = setInterval(() => tick((n) => n + 1), 1000);
    return () => clearInterval(timer);
  }, [live]);

  if (run.isLoading) return <StyledText desktopStyle="bodyDefaultRegular" className="p-6 text-muted-foreground">{t("run.loading")}</StyledText>;
  if (run.isError || !run.data) return <div className="p-6"><Banner type="error">{t("run.notFound")}</Banner></div>;
  const row = run.data;

  const robotRuns = driven.data?.runs || [];
  const selected = robotRuns.find((item) => item.id === picked) || robotRuns[0];
  const failedRobotRun = robotRuns.find((item) => item.status === "error");
  const heartbeats = (events.data || []).filter((event) => event.type === "heartbeat");
  const beat = heartbeats[heartbeats.length - 1] as { last?: string; last_sample?: { rss_kb?: number } } | undefined;
  const step = robotLive.data?.run?.current ? robotLive.data.run.step : null;
  const tickets = stdout.data?.tickets || [];
  const metrics = Object.entries(row.metrics || {});
  const args = params(row.params);
  const failed = FAILED.has(row.status);
  const robotLabel = robotName(robot || row.script_id);

  const openRobotRun = (id: string) => {
    setPicked(id);
    setTab("robot");
  };

  const runList = robotRuns.map((item) => `${localTime(item.createdAt)} · ${item.protocolName || t("common.unknownProtocol")} · ${wellWord(item.status)} (${item.id})`);
  const subject = t("run.subject", { run: row.run_id, script: row.script_id, robot: robotLabel, status: driverWord(row.status) });
  const overviewContext = {
    status: row.status,
    started: row.started_at,
    finished: row.finished_at,
    duration: duration(row.started_at, row.finished_at),
    exit_code: row.exit_code,
    error_excerpt: row.error_excerpt,
    robot_runs: runList,
    live_step: step,
    tickets,
  };
  const tabAsk: Record<Tab, AskTarget> = {
    overview: { area: t("run.areaOverview"), context: overviewContext },
    robot: { area: t("run.areaRobotRuns"), context: runList },
    timeline: { area: t("run.areaTimeline"), context: (events.data || []).map((event) => ({ type: event.type, ts: event.ts ?? event.last, payload: event.payload })) },
    output: { area: t("run.areaOutput"), context: (stdout.data?.text || "").split("\n").slice(-60).join("\n") },
    errors: { area: t("run.areaErrors"), context: row.error_excerpt || stderr.data?.text.split("\n").slice(-60).join("\n") || t("run.noErrorText") },
    summaries: { area: summaryName ? t("run.areaSummary", { name: summaryName }) : t("run.areaSummaries"), context: summaryName ? summary.data || "" : (summaries.data || []).map((item) => item.name) },
    tickets: { area: t("run.areaTickets"), context: tickets },
  };
  const tabs: Array<[Tab, string]> = [
    ["overview", t("common.overview")],
    ["robot", robotRuns.length ? t("run.robotRunsCount", { count: robotRuns.length }) : t("run.robotRunsTab")],
    ["timeline", t("common.timeline")],
    ["output", t("common.output")],
    ["errors", t("common.errors")],
    ["summaries", t("common.summaries")],
    ["tickets", tickets.length ? t("run.ticketsCount", { count: tickets.length }) : t("common.tickets")],
  ];

  return (
    <div className="h-full overflow-auto">
      <PageHeader
        title={t("run.driverTitle", { robot: robotLabel })}
        help="driverRun"
        subtitle={
          <>
            <span className="font-mono">{row.run_id.slice(0, 8)}</span> · {t("run.script", { id: row.script_id })} · <span className="nums">{localTime(row.started_at || row.created_at)}</span>
          </>
        }
        actions={
          <>
            {canStop && live && (
              <StopDriver
                runId={row.run_id}
                label={robotLabel}
                onStopped={() => {
                  void client.invalidateQueries({ queryKey: ["run", runId] });
                  void client.invalidateQueries({ queryKey: ["fleet"] });
                }}
              />
            )}
            <AskAgent subject={subject} target={tabAsk[tab]} />
          </>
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
              <BreadcrumbPage>{robotLabel}</BreadcrumbPage>
            </BreadcrumbItem>
          </BreadcrumbList>
        </Breadcrumb>
        <div className="mb-2 flex flex-wrap items-center gap-2">
          <DriverBadge status={row.status} runId={row.run_id} started={row.started_at} />
          {live && <span className="text-xs font-semibold text-[var(--live-text)]">{t("run.liveUpdates")}</span>}
        </div>
      </PageHeader>

      <div className="grid gap-4 px-6 py-5">
        <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
          <Stat label={live ? t("common.runningFor") : t("common.duration")} value={row.started_at ? duration(row.started_at, row.finished_at) : t("common.notStarted")} />
          <Stat label={t("run.robotRunsStarted")} value={driven.isLoading ? "…" : robotRuns.length} />
          {live ? (
            <Stat
              label={t("run.robotStepNow")}
              value={
                step ? (
                  <span className="grid gap-1">
                    <span>
                      {step.index}
                      {step.total ? ` / ${step.total}` : ""}
                    </span>
                    {step.total ? (
                      <span className="block h-1 overflow-hidden rounded-full bg-secondary">
                        <span className="block h-full bg-primary transition-[width] duration-500" style={{ width: `${Math.min(100, (step.index / step.total) * 100)}%` }} />
                      </span>
                    ) : null}
                  </span>
                ) : (
                  t("common.idle")
                )
              }
            />
          ) : (
            <Stat label={t("run.exitCode")} value={row.exit_code ?? "—"} tone={row.exit_code ? "text-error-text" : ""} />
          )}
          <Stat
            label={live ? t("run.lastHeartbeat") : t("run.heartbeats")}
            value={live ? ago(beat?.last) : heartbeats.reduce((sum, event) => sum + Number(event.count || 0), 0)}
          />
          <Stat label={t("run.ticketsFound")} value={tickets.length} tone={tickets.length ? "text-error-text" : ""} />
        </div>

        <Tabs tabs={tabs.map(([id, text]) => ({ text, isActive: tab === id, onClick: () => setTab(id) }))} />

        {tab === "overview" && (
          <div className="grid gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
            <div className="grid content-start gap-4">
              {live && robot && driven.data?.ip && <RobotLive robot={robot} ip={driven.data.ip} />}
              <Section
                title={failed || failedRobotRun ? t("run.whatWrong") : t("run.outcome")}
                ask={
                  <AskAgent
                    compact
                    subject={subject}
                    target={tabAsk.overview}
                    initialQuestion={failed ? t("run.explainError") : undefined}
                  />
                }
              >
                {!failed && !failedRobotRun ? (
                  <StyledText desktopStyle="bodyDefaultRegular" className="text-muted-foreground">
                    {live ? t("run.runningClean") : t("run.statusClean", { status: driverWord(row.status) })}
                  </StyledText>
                ) : (
                  <div className="grid gap-2">
                    {failed && (
                      <ErrorCard
                        error={{ errorType: t("run.driverStopped", { status: driverWord(row.status) }), detail: row.error_excerpt || t("run.noErrorMessage"), createdAt: row.finished_at || undefined }}
                        extra={row.exit_code != null && <> · {t("common.exitCode", { code: row.exit_code })}</>}
                        ask={
                          <Button size="xs" variant="outline" onClick={() => setTab("errors")}>
                            {t("run.seeOutput")}
                          </Button>
                        }
                      />
                    )}
                    {failedRobotRun && (
                      <ErrorCard
                        error={failedRobotRun.errors?.[0] || { errorType: t("run.robotRunFailed"), detail: failedRobotRun.protocolName || undefined }}
                        extra={<> · {t("run.robotRun", { id: failedRobotRun.id?.slice(0, 8) })} · {failedRobotRun.protocolName || t("common.unknownProtocol")}</>}
                        ask={
                          <Button size="xs" variant="outline" onClick={() => failedRobotRun.id && openRobotRun(failedRobotRun.id)}>
                            {t("run.openRun")}
                          </Button>
                        }
                      />
                    )}
                  </div>
                )}
              </Section>
              <Section title={t("run.robotRunsByDriver")} ask={<AskAgent compact subject={subject} target={tabAsk.robot} />}>
                {robotRuns.length ? (
                  <ul className="grid gap-1">
                    {robotRuns.map((item) => (
                      <li key={item.id}>
                        <button type="button" onClick={() => item.id && openRobotRun(item.id)} className="flex w-full items-center gap-3 rounded-md px-2 py-1.5 text-left text-sm hover:bg-muted">
                          <RunWell status={item.status} label={wellWord(item.status)} size={16} />
                          <span className="min-w-0 flex-1 truncate">{item.protocolName || t("common.unknownProtocol")}</span>
                          <span className="text-muted-foreground">{wellWord(item.status)}</span>
                          <span className="nums whitespace-nowrap text-right text-muted-foreground">{localTime(item.createdAt)}</span>
                        </button>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <StyledText desktopStyle="bodyDefaultRegular" className="text-muted-foreground">
                    {driven.isLoading ? t("common.looking") : t("run.noRobotRunsWhile")}
                  </StyledText>
                )}
              </Section>
            </div>
            <div className="grid content-start gap-4">
              <Section title={t("common.driver")}>
                <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
                  <dt className="text-muted-foreground">{t("common.script")}</dt>
                  <dd className="font-mono text-xs">{row.script_id}</dd>
                  <dt className="text-muted-foreground">{t("common.robot")}</dt>
                  <dd>{robotLabel}</dd>
                  {row.requested_by && (
                    <>
                      <dt className="text-muted-foreground">{t("run.startedBy")}</dt>
                      <dd className="break-words">{row.requested_by}</dd>
                    </>
                  )}
                  {row.request_reason && (
                    <>
                      <dt className="text-muted-foreground">{t("common.reason")}</dt>
                      <dd className="break-words">{row.request_reason}</dd>
                    </>
                  )}
                  <dt className="text-muted-foreground">{t("common.queued")}</dt>
                  <dd className="nums">{localTime(row.created_at)}</dd>
                  <dt className="text-muted-foreground">{t("common.started")}</dt>
                  <dd className="nums">{row.started_at ? localTime(row.started_at) : "—"}</dd>
                  <dt className="text-muted-foreground">{t("common.finished")}</dt>
                  <dd className="nums">{row.finished_at ? localTime(row.finished_at) : live ? t("common.stillGoing") : "—"}</dd>
                  {live && beat?.last_sample?.rss_kb && (
                    <>
                      <dt className="text-muted-foreground">{t("common.memory")}</dt>
                      <dd className="nums">{Math.round(beat.last_sample.rss_kb / 1024)} MB</dd>
                    </>
                  )}
                </dl>
                {Object.keys(args).length > 0 && (
                  <div className="mt-3 border-t pt-3">
                    <StyledText desktopStyle="captionSemiBold" className="text-muted-foreground">{t("common.parameters")}</StyledText>
                    <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
                      {Object.entries(args).map(([key, value]) => (
                        <div key={key} className="contents">
                          <dt className="text-muted-foreground">{key}</dt>
                          <dd className="break-all font-mono text-xs">{typeof value === "string" ? value : JSON.stringify(value)}</dd>
                        </div>
                      ))}
                    </dl>
                  </div>
                )}
              </Section>
              <Section title={t("run.findings")} ask={<AskAgent compact subject={subject} target={{ area: t("run.areaFindings"), context: { tickets, summaries: stdout.data?.summaries, logs_collected: stdout.data?.logs_collected, metrics: row.metrics } }} />}>
                <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
                  <dt className="text-muted-foreground">{t("run.logsCollected")}</dt>
                  <dd className="nums">{stdout.data?.logs_collected ?? "—"}</dd>
                  <dt className="text-muted-foreground">{t("common.summaries")}</dt>
                  <dd className="nums">{stdout.data?.summaries.length ?? "—"}</dd>
                  {metrics.map(([key, value]) => (
                    <div key={key} className="contents">
                      <dt className="text-muted-foreground">{words(key)}</dt>
                      <dd className="nums">{key === "duration_s" ? duration(new Date(0).toISOString(), new Date(value * 1000).toISOString()) : value}</dd>
                    </div>
                  ))}
                </dl>
                {tickets.length > 0 && (
                  <div className="mt-3 flex flex-wrap gap-2">
                    {tickets.map((key) => (
                      <a key={key} href={`https://opentrons.atlassian.net/browse/${key}`} target="_blank" rel="noreferrer">
                        <Tag type="interactive" text={key} iconName="open-in-new" iconPosition="right" />
                      </a>
                    ))}
                  </div>
                )}
              </Section>
            </div>
          </div>
        )}

        {tab === "robot" &&
          (selected?.id && robot ? (
            <div className="grid gap-4">
              {robotRuns.length > 1 && (
                <div className="flex flex-wrap gap-2">
                  {robotRuns.map((item: ProtocolRun) => (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => item.id && setPicked(item.id)}
                      className={`flex items-center gap-2 rounded-lg border px-3 py-1.5 text-sm ${item.id === selected.id ? "border-primary bg-accent font-semibold" : "bg-card hover:bg-muted"}`}
                    >
                      <RunWell status={item.status} label={wellWord(item.status)} size={14} />
                      <span className="max-w-56 truncate">{item.protocolName || t("common.unknownProtocol")}</span>
                      <span className="nums text-muted-foreground">{localTime(item.createdAt)}</span>
                    </button>
                  ))}
                </div>
              )}
              <div className="rounded-lg border bg-background p-4">
                <RobotRunView key={selected.id} robot={robot} runId={selected.id} embedded />
              </div>
            </div>
          ) : (
            <InfoScreen
              content={driven.isLoading ? t("run.lookingForRuns") : t("run.noRobotRuns")}
              subContent={t("run.last12")}
              backgroundColor="var(--white)"
            />
          ))}

        {tab === "timeline" && (
          <ol className="grid gap-1">
            {(events.data || []).map((event, index) => (
              <li key={index}>
                <ListItem type={String(event.type).includes("error") || String(event.type).includes("fail") ? "error" : "default"} padding="0.5rem 1rem" justifyContent="space-between">
                  <StyledText desktopStyle="bodyDefaultSemiBold">{words(String(event.type))}</StyledText>
                  <StyledText desktopStyle="bodyDefaultRegular" className="nums text-muted-foreground">
                    {event.type === "heartbeat" ? t("run.samples", { count: String(event.count), time: localTime(String(event.last || "")) }) : localTime(String(event.ts || ""))}
                  </StyledText>
                </ListItem>
              </li>
            ))}
            {!events.data?.length && <InfoScreen content={t("run.noEvents")} backgroundColor="var(--white)" />}
          </ol>
        )}
        {tab === "output" && (
          <Terminal output={stdout.data?.text || t("run.noOutput")} isStreaming={live} autoScroll className="max-h-[60vh]">
            <TerminalContent />
          </Terminal>
        )}
        {tab === "errors" && (
          <StackTrace defaultOpen trace={stderr.data?.text || row.error_excerpt || t("run.noErrorText")}>
            <StackTraceHeader>
              <StackTraceError>
                <StackTraceErrorMessage>{driverWord(row.status)}</StackTraceErrorMessage>
              </StackTraceError>
              <StackTraceActions>
                <StackTraceCopyButton />
                <StackTraceExpandButton />
              </StackTraceActions>
            </StackTraceHeader>
            <StackTraceContent>
              <StackTraceFrames />
            </StackTraceContent>
          </StackTrace>
        )}
        {tab === "summaries" && (
          <div className="grid gap-4 lg:grid-cols-[280px_1fr]">
            <div className="grid min-w-0 content-start gap-1">
              {(summaries.data || []).map((item) => (
                <button
                  key={item.name}
                  type="button"
                  aria-current={summaryName === item.name ? "true" : undefined}
                  onClick={() => setSummaryName(item.name)}
                  className="block w-full min-w-0 cursor-pointer text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring rounded-md"
                >
                  <ListItem type="default" padding="0.5rem 1rem" className="min-w-0 overflow-hidden">
                    <StyledText desktopStyle={summaryName === item.name ? "bodyDefaultSemiBold" : "bodyDefaultRegular"} className="block min-w-0 truncate font-mono text-primary" title={item.name}>
                      {item.name}
                    </StyledText>
                  </ListItem>
                </button>
              ))}
              {!summaries.data?.length && <InfoScreen content={t("run.noSummaries")} backgroundColor="var(--white)" />}
            </div>
            {summary.data && (
              <div className="min-w-0 max-w-[68ch] rounded-lg bg-card p-4">
                <MessageResponse>{summary.data}</MessageResponse>
              </div>
            )}
          </div>
        )}
        {tab === "tickets" &&
          (tickets.length ? (
            <div className="flex flex-wrap gap-2">
              {tickets.map((key) => (
                <a key={key} href={`https://opentrons.atlassian.net/browse/${key}`} target="_blank" rel="noreferrer">
                  <Tag type="interactive" text={key} iconName="open-in-new" iconPosition="right" />
                </a>
              ))}
            </div>
          ) : (
            <InfoScreen content={t("run.noTickets")} backgroundColor="var(--white)" />
          ))}
      </div>
    </div>
  );
}
