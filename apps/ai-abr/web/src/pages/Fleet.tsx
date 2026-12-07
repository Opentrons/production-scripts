import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import { toast } from "sonner";
import { Pin } from "lucide-react";
import { Banner, Chip, PrimaryButton, StyledText, Tag } from "@opentrons/components";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { CHIP } from "../components/DriverBadge";
import { PageHeader } from "../components/PageHeader";
import { RobotMenu } from "../components/RobotMenu";
import { RunPlate } from "../components/RunPlate";
import { plateCount, useTier } from "@/hooks/use-tier";
import { api } from "../lib/api";
import { words } from "../lib/commands";
import { localTime } from "../lib/time";
import type { ProtocolRun, Robot, RobotSummary } from "../lib/types";
import { usePins, useSession } from "../session";
import { robotName } from "../lib/robot";

function currentRun(robot: Robot): ProtocolRun | undefined {
  const runs = robot.protocol_runs || [];
  return runs.find((run) => run.status === "live") ?? runs.at(-1);
}

function RobotStatus({ run }: { run?: ProtocolRun }) {
  const { t } = useTranslation();
  const tone = run?.status ?? "idle";
  const text = run ? words(run.robotStatus || run.status) : t("common.idle");
  const title = [run?.protocolName, run?.startedAt ? localTime(run.startedAt) : ""].filter(Boolean).join(" · ");
  return (
    <span title={title || text} className="inline-flex">
      <Chip type={CHIP[tone]} text={text} chipSize="small" background pulseIcon={tone === "live"} hasIcon={tone === "live" || tone === "error"} />
    </span>
  );
}

function counts(robots: Robot[]) {
  let running = 0;
  let failed = 0;
  for (const robot of robots) {
    const run = currentRun(robot);
    if (run?.status === "live") running += 1;
    else if (run?.status === "error") failed += 1;
  }
  return { running, failed, total: robots.length };
}

function AddRobot() {
  const { t } = useTranslation();
  const { user } = useSession();
  const client = useQueryClient();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [ip, setIp] = useState("");
  const [busy, setBusy] = useState(false);
  const role = user?.role || "manager";
  if (role !== "developer" && role !== "operator" && role !== "admin") return null;

  function close(next: boolean) {
    setOpen(next);
    if (!next) setIp("");
  }

  return (
    <>
      <PrimaryButton onClick={() => setOpen(true)}>{t("fleet.addRobot")}</PrimaryButton>
      <Dialog open={open} onOpenChange={close}>
        <DialogContent>
          <form
            className="grid gap-4"
            onSubmit={(event) => {
              event.preventDefault();
              const address = ip.trim();
              if (!address || busy) return;
              setBusy(true);
              void api
                .addRobot(address)
                .then((robot) => {
                  toast(robot.added ? t("fleet.added", { name: robotName(robot.robot) }) : t("fleet.already", { name: robotName(robot.robot) }));
                  close(false);
                  void client.invalidateQueries({ queryKey: ["fleet"] });
                  void navigate({ to: "/fleet/$robot", params: { robot: robot.robot } });
                })
                .catch((error: Error) => toast.error(error.message))
                .finally(() => setBusy(false));
            }}
          >
            <DialogHeader>
              <DialogTitle>{t("fleet.addRobot")}</DialogTitle>
              <DialogDescription>{t("fleet.addHelp")}</DialogDescription>
            </DialogHeader>
            <Input
              value={ip}
              onChange={(event) => setIp(event.target.value)}
              placeholder={t("fleet.ipPlaceholder")}
              inputMode="decimal"
              autoComplete="off"
              aria-label={t("fleet.ip")}
              autoFocus
              required
            />
            <DialogFooter>
              <PrimaryButton type="submit" disabled={busy || !ip.trim()}>
                {busy ? t("fleet.adding") : t("fleet.add")}
              </PrimaryButton>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </>
  );
}

export function FleetPage() {
  const { t } = useTranslation();
  const fleet = useQuery({ queryKey: ["fleet"], queryFn: api.fleet, refetchInterval: 5000 });
  const robots = fleet.data || [];
  const tally = counts(robots);
  const tier = useTier();
  const wells = plateCount(tier);
  const compact = tier === "phone" || tier === "tablet";
  const summaries = useQuery({ queryKey: ["robots"], queryFn: api.robots });
  const summary = new Map((summaries.data || []).map((item) => [item.robot, item]));
  const extras = [tally.failed ? t("fleet.stoppedAfterErrors", { count: tally.failed }) : ""].filter(Boolean);
  const { pins, toggle } = usePins("robot");
  const [query, setQuery] = useState("");
  const needle = query.trim().toLowerCase();
  const shown = robots
    .filter((robot) => !needle || [robotName(robot.robot), robot.robot, robot.ip].some((text) => text.toLowerCase().includes(needle)))
    .sort((a, b) => Number(pins.includes(b.robot)) - Number(pins.includes(a.robot)));
  const label = (robot: Robot) => (
    <>
      <Link to="/fleet/$robot" params={{ robot: robot.robot }} className="font-semibold text-primary">
        {robotName(robot.robot)}
      </Link>
      {pins.includes(robot.robot) && <Pin className="ml-1.5 inline size-3.5 text-muted-foreground" aria-label={t("fleet.pinned")} />}
      {!robot.reachable && <StyledText desktopStyle="captionRegular" className="text-error-text">{t("fleet.notReachable")}</StyledText>}
      {compact && context(summary.get(robot.robot)) && <StyledText desktopStyle="captionRegular" className="nums text-muted-foreground">{context(summary.get(robot.robot))}</StyledText>}
    </>
  );
  const context = (item?: RobotSummary) =>
    item && (item.note_count || item.chat_count)
      ? [t("robots.noteCount", { count: item.note_count }), t("robots.chatCount", { count: item.chat_count })].join(" · ")
      : "";
  const menu = (robot: Robot) => <RobotMenu robot={robot.robot} pinned={pins.includes(robot.robot)} onPin={(on) => toggle(robot.robot, on)} />;

  return (
    <div className="h-full overflow-auto">
      <PageHeader
        title={fleet.isLoading ? t("fleet.loading") : fleet.isError ? t("fleet.loadError") : t("fleet.runningTitle", { running: tally.running, total: tally.total })}
        subtitle={fleet.isError ? undefined : extras.join(", ") || t("fleet.noExceptions")}
        actions={<AddRobot />}
        help="fleet"
      />
      {fleet.isError && (
        <div className="px-4 pt-4 md:px-6">
          <Banner type="error">{(fleet.error as Error).message}</Banner>
        </div>
      )}
      <div className="px-3 pt-3 md:px-6 md:pt-4">
        <Input
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder={t("fleet.search")}
          aria-label={t("fleet.search")}
          className="max-w-sm bg-card"
        />
      </div>
      {robots.length > 0 && !shown.length && (
        <StyledText desktopStyle="bodyDefaultRegular" className="px-4 pt-4 text-muted-foreground md:px-6">{t("fleet.noMatch", { query: query.trim() })}</StyledText>
      )}
      {!shown.length ? null : tier === "phone" ? (
        <ul className="m-3 overflow-hidden rounded-lg bg-card">
          {shown.map((robot) => {
            const name = robotName(robot.robot);
            return (
              <li key={robot.ip} className="border-b px-4 py-3">
                <div className="flex min-h-10 items-center justify-between gap-3">
                  <div>{label(robot)}</div>
                  <div className="flex items-center gap-1">
                    <RobotStatus run={currentRun(robot)} />
                    {menu(robot)}
                  </div>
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
            <TableHead>{t("common.robot")}</TableHead>
            {tier === "wide" && <TableHead>{t("fleet.reachable")}</TableHead>}
            <TableHead>{t("robot.status")}</TableHead>
            <TableHead>{t("fleet.lastRuns", { count: wells })}</TableHead>
            <TableHead>{t("fleet.tickets7d")}</TableHead>
            {!compact && <TableHead>{t("fleet.notesChats")}</TableHead>}
            <TableHead className="w-10"><span className="sr-only">{t("fleet.actions")}</span></TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {shown.map((robot) => {
            const name = robotName(robot.robot);
            return (
              <TableRow key={robot.ip}>
                <TableCell>{label(robot)}</TableCell>
                {tier === "wide" && <TableCell>{robot.reachable ? t("common.yes") : t("common.no")}</TableCell>}
                <TableCell>
                  <RobotStatus run={currentRun(robot)} />
                </TableCell>
                <TableCell>
                  <RunPlate robot={name} runs={robot.protocol_runs || []} count={wells} size={compact ? 24 : 20} />
                </TableCell>
                <TableCell>
                  {robot.tickets_7d.length ? (
                    <span className="flex flex-wrap gap-1">{robot.tickets_7d.map((key) => <Tag key={key} type="default" text={key} />)}</span>
                  ) : (
                    <StyledText desktopStyle="bodyDefaultRegular" className="text-muted-foreground">{t("common.none")}</StyledText>
                  )}
                </TableCell>
                {!compact && (
                  <TableCell>
                    <StyledText desktopStyle="bodyDefaultRegular" className="nums text-muted-foreground">{context(summary.get(robot.robot)) || t("common.none")}</StyledText>
                  </TableCell>
                )}
                <TableCell>{menu(robot)}</TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
      </div>
      )}
    </div>
  );
}
