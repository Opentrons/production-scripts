import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "@tanstack/react-router";
import { useState } from "react";
import { MessageResponse } from "@/components/ai-elements/message";
import { StackTrace, StackTraceContent, StackTraceError, StackTraceErrorMessage, StackTraceHeader } from "@/components/ai-elements/stack-trace";
import { Terminal, TerminalContent } from "@/components/ai-elements/terminal";
import { Breadcrumb, BreadcrumbItem, BreadcrumbLink, BreadcrumbList, BreadcrumbPage, BreadcrumbSeparator } from "@/components/ui/breadcrumb";
import { Banner, InfoScreen, ListItem, StyledText, Tabs, Tag } from "@opentrons/components";
import { AskAgent, type AskTarget } from "../components/AskAgent";
import { DriverBadge } from "../components/DriverBadge";
import { PageHeader } from "../components/PageHeader";
import { api } from "../lib/api";
import { driverWord } from "../lib/status";
import { localTime } from "../lib/time";
import { robotName } from "../lib/robot";

const TABS = [
  ["timeline", "Timeline"],
  ["output", "Output"],
  ["errors", "Errors"],
  ["summaries", "Summaries"],
  ["tickets", "Tickets"],
] as const;

export function RunDetailPage() {
  const { runId } = useParams({ strict: false }) as { runId: string };
  const run = useQuery({ queryKey: ["run", runId], queryFn: () => api.run(runId) });
  const events = useQuery({ queryKey: ["events", runId], queryFn: () => api.events(runId) });
  const stdout = useQuery({ queryKey: ["stdout", runId], queryFn: () => api.stdout(runId) });
  const stderr = useQuery({ queryKey: ["stderr", runId], queryFn: () => api.stderr(runId) });
  const summaries = useQuery({
    queryKey: ["summaries", run.data?.script_id],
    queryFn: () => api.summaries(run.data?.script_id),
    enabled: !!run.data?.script_id,
  });
  const [tab, setTab] = useState<(typeof TABS)[number][0]>("timeline");
  const [summaryName, setSummaryName] = useState("");
  const summary = useQuery({ queryKey: ["summary", summaryName], queryFn: () => api.summary(summaryName), enabled: !!summaryName });

  if (run.isLoading) return <StyledText desktopStyle="bodyDefaultRegular" className="p-6 text-muted-foreground">Loading run…</StyledText>;
  if (run.isError || !run.data) return <div className="p-6"><Banner type="error">This run was not found.</Banner></div>;
  const row = run.data;

  const subject = `ABR driver run ${row.run_id} on ${robotName(row.script_id)} (${driverWord(row.status)}).`;
  const tabAsk: Record<(typeof TABS)[number][0], AskTarget> = {
    timeline: { area: "the driver run timeline", context: (events.data || []).map((event) => ({ type: event.type, ts: event.ts ?? event.last, payload: event.payload })) },
    output: { area: "the driver output", context: (stdout.data?.text || "").split("\n").slice(-60).join("\n") },
    errors: { area: "the driver errors", context: row.error_excerpt || stderr.data?.text.split("\n").slice(-60).join("\n") || "No error text." },
    summaries: { area: summaryName ? `the summary ${summaryName}` : "the robot's summaries", context: summaryName ? summary.data || "" : (summaries.data || []).map((item) => item.name) },
    tickets: { area: "the tickets this run mentioned", context: stdout.data?.tickets || [] },
  };

  return (
    <div className="h-full overflow-auto">
      <PageHeader
        title={robotName(row.script_id)}
        subtitle={<><span className="font-mono">{row.run_id}</span> · <span className="nums">{localTime(row.started_at || row.created_at)}</span></>}
        actions={<AskAgent subject={subject} target={tabAsk[tab]} />}
      >
        <Breadcrumb className="mb-2">
          <BreadcrumbList>
            <BreadcrumbItem>
              <BreadcrumbLink asChild>
                <Link to="/runs">Runs</Link>
              </BreadcrumbLink>
            </BreadcrumbItem>
            <BreadcrumbSeparator />
            <BreadcrumbItem>
              <BreadcrumbPage>{robotName(row.script_id)}</BreadcrumbPage>
            </BreadcrumbItem>
          </BreadcrumbList>
        </Breadcrumb>
        <div className="mb-2">
          <DriverBadge status={row.status} runId={row.run_id} started={row.started_at} />
        </div>
      </PageHeader>
      <div className="px-6 py-5">
        <Tabs tabs={TABS.map(([id, text]) => ({ text, isActive: tab === id, onClick: () => setTab(id) }))} />
        <div className="mt-4">
          {tab === "timeline" && (
            <ol className="grid gap-1">
              {(events.data || []).map((event, index) => (
                <li key={index}>
                  <ListItem type={String(event.type).includes("error") || String(event.type).includes("fail") ? "error" : "default"} padding="0.5rem 1rem" justifyContent="space-between">
                    <StyledText desktopStyle="bodyDefaultSemiBold">{String(event.type)}</StyledText>
                    <StyledText desktopStyle="bodyDefaultRegular" className="nums text-muted-foreground">
                      {event.type === "heartbeat" ? `${String(event.count)} samples · last ${localTime(String(event.last || ""))}` : localTime(String(event.ts || ""))}
                    </StyledText>
                  </ListItem>
                </li>
              ))}
              {!events.data?.length && <InfoScreen content="No events recorded yet" backgroundColor="var(--white)" />}
            </ol>
          )}
          {tab === "output" && (
            <Terminal output={stdout.data?.text || "No output yet."} className="max-h-[60vh]">
              <TerminalContent />
            </Terminal>
          )}
          {tab === "errors" && (
            <StackTrace defaultOpen trace={row.error_excerpt || stderr.data?.text || "No error text."}>
              <StackTraceHeader>
                <StackTraceError>
                  <StackTraceErrorMessage>{driverWord(row.status)}</StackTraceErrorMessage>
                </StackTraceError>
              </StackTraceHeader>
              <StackTraceContent />
            </StackTrace>
          )}
          {tab === "summaries" && (
            <div className="grid gap-4 lg:grid-cols-[280px_1fr]">
              <div className="grid content-start gap-1">
                {(summaries.data || []).map((item) => (
                  <ListItem key={item.name} type="default" padding="0.5rem 1rem" onClick={() => setSummaryName(item.name)}>
                    <StyledText desktopStyle={summaryName === item.name ? "bodyDefaultSemiBold" : "bodyDefaultRegular"} className="cursor-pointer truncate font-mono text-primary">
                      {item.name}
                    </StyledText>
                  </ListItem>
                ))}
                {!summaries.data?.length && <InfoScreen content="No summaries for this robot" backgroundColor="var(--white)" />}
              </div>
              {summary.data && (
                <div className="max-w-[68ch] rounded-lg bg-card p-4">
                  <MessageResponse>{summary.data}</MessageResponse>
                </div>
              )}
            </div>
          )}
          {tab === "tickets" &&
            (stdout.data?.tickets?.length ? (
              <div className="flex flex-wrap gap-2">
                {stdout.data.tickets.map((key) => (
                  <a key={key} href={`https://opentrons.atlassian.net/browse/${key}`} target="_blank" rel="noreferrer">
                    <Tag type="interactive" text={key} iconName="open-in-new" iconPosition="right" />
                  </a>
                ))}
              </div>
            ) : (
              <InfoScreen content="No ticket keys in this run's output" backgroundColor="var(--white)" />
            ))}
        </div>
      </div>
    </div>
  );
}
