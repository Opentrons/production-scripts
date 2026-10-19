import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "@tanstack/react-router";
import { toast } from "sonner";
import { Banner, ListItem, PrimaryButton, SecondaryButton, StyledText, Tag } from "@opentrons/components";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { DriverBadge } from "../components/DriverBadge";
import { PageHeader } from "../components/PageHeader";
import { ProtocolDownload } from "../components/ProtocolDownload";
import { RobotLive } from "../components/RobotLive";
import { RunPlate } from "../components/RunPlate";
import { plateCount, useTier } from "@/hooks/use-tier";
import { api } from "../lib/api";
import { WELL_WORD, driverTone, robotStatus } from "../lib/status";
import { localTime } from "../lib/time";
import type { DriverMode, Robot } from "../lib/types";
import { useSession } from "../session";
import { newId } from "../lib/id";
import { robotName } from "../lib/robot";

function counts(robots: Robot[]) {
  let running = 0;
  let queued = 0;
  let failed = 0;
  for (const robot of robots) {
    const status = robotStatus(robot);
    if (status === "running") running += 1;
    else if (status === "queued") queued += 1;
    else if (status === "failed" || status === "crashed" || status === "timed_out") failed += 1;
  }
  return { running, queued, failed, total: robots.length };
}

export function FleetPage() {
  const fleet = useQuery({ queryKey: ["fleet"], queryFn: api.fleet, refetchInterval: 5000 });
  const robots = fleet.data || [];
  const tally = counts(robots);
  const tier = useTier();
  const wells = plateCount(tier);
  const compact = tier === "phone" || tier === "tablet";
  const params = useParams({ strict: false }) as { robot?: string };
  const selected = robots.find((robot) => robot.robot === params.robot || robot.drivers.includes(params.robot || "") || robot.ip === params.robot);
  const navigate = useNavigate();
  const extras = [tally.failed ? `${tally.failed} stopped after errors` : "", tally.queued ? `${tally.queued} queued` : ""].filter(Boolean);

  return (
    <div className="h-full overflow-auto">
      <PageHeader
        title={fleet.isLoading ? "Loading the fleet…" : fleet.isError ? "Fleet list did not load" : <><span className="nums">{tally.running} of {tally.total}</span> robots running</>}
        subtitle={fleet.isError ? undefined : extras.join(", ") || "No exceptions right now"}
      />
      {fleet.isError && (
        <div className="px-4 pt-4 md:px-6">
          <Banner type="error">{(fleet.error as Error).message}</Banner>
        </div>
      )}
      {tier === "phone" ? (
        <ul className="m-3 overflow-hidden rounded-lg bg-card">
          {robots.map((robot) => {
            const name = robotName(robot.robot);
            const status = robot.active_driver?.status || robot.last_finished?.status;
            return (
              <li key={robot.ip} className="border-b px-4 py-3">
                <div className="flex min-h-10 items-center justify-between gap-3">
                  <div>
                    <Link to="/fleet/$robot" params={{ robot: robot.robot }} className="font-semibold text-primary">
                      {name}
                    </Link>
                    {!robot.reachable && <StyledText desktopStyle="captionRegular" className="text-error-text">Robot not reachable</StyledText>}
                  </div>
                  <DriverBadge status={status} runId={robot.active_driver?.run_id || robot.last_finished?.run_id} started={robot.active_driver?.started_at} />
                </div>
                <div className="mt-1">
                  <RunPlate robot={name} runs={robot.protocol_runs || []} count={wells} size={24} />
                </div>
              </li>
            );
          })}
        </ul>
      ) : (
      <div className="m-4 overflow-hidden rounded-lg bg-card md:m-6">
      <Table>
        <TableHeader className="[&_th]:text-[12px] [&_th]:font-semibold [&_th]:text-muted-foreground">
          <TableRow>
            <TableHead>Robot</TableHead>
            {tier === "wide" && <TableHead>Reachable</TableHead>}
            <TableHead>Driver</TableHead>
            <TableHead>Last {wells} protocol runs</TableHead>
            <TableHead>Tickets, 7 days</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {robots.map((robot) => {
            const name = robotName(robot.robot);
            const status = robot.active_driver?.status || robot.last_finished?.status;
            return (
              <TableRow key={robot.ip}>
                <TableCell>
                  <Link to="/fleet/$robot" params={{ robot: robot.robot }} className="font-semibold text-primary">
                    {name}
                  </Link>
                  {!robot.reachable && <StyledText desktopStyle="captionRegular" className="text-error-text">Robot not reachable</StyledText>}
                </TableCell>
                {tier === "wide" && <TableCell>{robot.reachable ? "Yes" : "No"}</TableCell>}
                <TableCell>
                  <DriverBadge status={status} runId={robot.active_driver?.run_id || robot.last_finished?.run_id} started={robot.active_driver?.started_at} />
                </TableCell>
                <TableCell>
                  <RunPlate robot={name} runs={robot.protocol_runs || []} count={wells} size={compact ? 24 : 20} />
                </TableCell>
                <TableCell>
                  {robot.tickets_7d.length ? (
                    <span className="flex flex-wrap gap-1">{robot.tickets_7d.map((key) => <Tag key={key} type="default" text={key} />)}</span>
                  ) : (
                    <StyledText desktopStyle="bodyDefaultRegular" className="text-muted-foreground">None</StyledText>
                  )}
                </TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
      </div>
      )}
      <Sheet open={!!selected} onOpenChange={(open) => !open && void navigate({ to: "/fleet" })}>
        <SheetContent className="w-[min(100%,560px)] overflow-auto sm:max-w-[560px]">
          {selected && (
            <>
              <SheetHeader>
                <SheetTitle asChild>
                  <StyledText desktopStyle="headingSmallBold" as="h2">{robotName(selected.robot)}</StyledText>
                </SheetTitle>
              </SheetHeader>
              <RobotDrawer robot={selected} />
            </>
          )}
        </SheetContent>
      </Sheet>
    </div>
  );
}

function RobotDrawer({ robot }: { robot: Robot }) {
  const { user } = useSession();
  const client = useQueryClient();
  const navigate = useNavigate();
  const role = user?.role || "manager";
  const canStart = role === "developer" || role === "operator" || role === "admin";
  const canStop = role === "operator" || role === "admin";
  const [mode, setMode] = useState<DriverMode>("24/7");
  const runs = useQuery({
    queryKey: ["runs", robot.drivers.join(",")],
    queryFn: () => api.runs(`?script_id=${robot.drivers[0]}&limit=8`),
    enabled: robot.drivers.length > 0,
  });
  const protocolRuns = robot.protocol_runs
    .filter((run) => run.id)
    .sort((a, b) => (b.createdAt || "").localeCompare(a.createdAt || ""));

  return (
    <div className="px-4 pb-6">
      <StyledText desktopStyle="bodyDefaultRegular" className="text-muted-foreground">{robot.ip}</StyledText>
      <RobotLive robot={robot.robot} ip={robot.ip} />
      <div className="mt-4 flex flex-wrap gap-2">
        {canStart && robot.drivers.length > 0 && (
          <Select value={mode} onValueChange={(value) => setMode(value as DriverMode)}>
            <SelectTrigger className="w-56 bg-card" aria-label="Run schedule">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="24/7">24/7, until stopped</SelectItem>
              <SelectItem value="12/7">12/7, stop after 12 hours</SelectItem>
            </SelectContent>
          </Select>
        )}
        {canStart &&
          robot.drivers.map((script) => (
            <PrimaryButton
              key={script}
              onClick={() =>
                void api.start(script, mode).then(() => {
                  toast(`Started ${robotName(script)} (${mode})`);
                  void client.invalidateQueries({ queryKey: ["fleet"] });
                }).catch((error: Error) => toast.error(`Could not start ${robotName(script)}: ${error.message}`))
              }
            >
              Start {robotName(script)}
            </PrimaryButton>
          ))}
        {canStop && robot.active_driver && (
          <SecondaryButton isDangerous onClick={() => void api.cancel(robot.active_driver!.run_id, false).then(() => toast("Stop requested. An approval is waiting.")).catch((error: Error) => toast.error(`Could not stop: ${error.message}`))}>
            Stop driver
          </SecondaryButton>
        )}
        <SecondaryButton
          onClick={() =>
            void navigate({
              to: "/chat/$conversationId",
              params: { conversationId: newId() },
              search: { draft: `How is ${robotName(robot.robot)} doing?` },
            })
          }
        >
          Ask about this
        </SecondaryButton>
      </div>
      <StyledText desktopStyle="bodyLargeSemiBold" as="h3" className="mt-6 mb-2">Protocol runs</StyledText>
      <div className="grid gap-1">
        {protocolRuns.map((run) => (
          <ListItem key={run.id} type={run.status === "error" ? "error" : "default"} padding="0.75rem 1rem" justifyContent="space-between" alignItems="center">
            <div className="min-w-0">
              <Link to="/runs/robot/$robot/$runId" params={{ robot: robot.robot, runId: run.id! }} className="line-clamp-2 break-words font-semibold text-primary">
                {run.protocolName || "Unknown protocol"}
              </Link>
              <StyledText desktopStyle="captionRegular" className="nums text-muted-foreground">
                {WELL_WORD[run.status]} · {localTime(run.startedAt || run.createdAt)}
              </StyledText>
            </div>
            {run.protocolId && <ProtocolDownload robot={robot.robot} runId={run.id!} />}
          </ListItem>
        ))}
        {!protocolRuns.length && <StyledText desktopStyle="bodyDefaultRegular" className="text-muted-foreground">No protocol runs seen on this robot.</StyledText>}
      </div>
      <StyledText desktopStyle="bodyLargeSemiBold" as="h3" className="mt-6 mb-2">Driver runs</StyledText>
      {robot.drivers.length === 0 ? (
        <StyledText desktopStyle="bodyDefaultRegular" className="text-muted-foreground">No driver script for this robot.</StyledText>
      ) : (
      <div className="grid gap-1">
        {(runs.data?.runs || []).map((run) => (
          <ListItem key={run.run_id} type={driverTone(run.status) === "error" ? "error" : "default"} padding="0.75rem 1rem" justifyContent="space-between" alignItems="center">
            <div>
              <Link to="/runs/$runId" params={{ runId: run.run_id }} className="font-semibold text-primary">
                {robotName(run.script_id)}
              </Link>
              <StyledText desktopStyle="captionRegular" className="nums text-muted-foreground">{localTime(run.created_at)}</StyledText>
            </div>
            <DriverBadge status={run.status} runId={run.run_id} started={run.started_at} />
          </ListItem>
        ))}
        {!runs.data?.runs.length && <StyledText desktopStyle="bodyDefaultRegular" className="text-muted-foreground">No driver runs yet.</StyledText>}
      </div>
      )}
    </div>
  );
}
