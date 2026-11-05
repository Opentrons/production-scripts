import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "@tanstack/react-router";
import { toast } from "sonner";
import { MoreHorizontal, Pin, PinOff, Trash2 } from "lucide-react";
import { Banner, ListItem, PrimaryButton, SecondaryButton, StyledText, Tag } from "@opentrons/components";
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
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { DriverBadge } from "../components/DriverBadge";
import { OddCard } from "../components/OddCard";
import { PageHeader } from "../components/PageHeader";
import { ProtocolDownload } from "../components/ProtocolDownload";
import { RobotLive } from "../components/RobotLive";
import { RunPlate } from "../components/RunPlate";
import { StopDriver } from "../components/StopDriver";
import { plateCount, useTier } from "@/hooks/use-tier";
import { api } from "../lib/api";
import { driverTone, robotStatus, wellWord } from "../lib/status";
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
    if ((robot.protocol_runs || []).some((run) => run.status === "live")) running += 1;
    const status = robotStatus(robot);
    if (status === "queued") queued += 1;
    else if (status === "failed" || status === "crashed" || status === "timed_out") failed += 1;
  }
  return { running, queued, failed, total: robots.length };
}

const PINS = "fleet.pins";

function usePins() {
  const [pins, setPins] = useState<string[]>(() => {
    try {
      const saved = JSON.parse(localStorage.getItem(PINS) || "[]");
      return Array.isArray(saved) ? saved : [];
    } catch {
      return [];
    }
  });
  function toggle(robot: string, on = !pins.includes(robot)) {
    const next = on ? [...new Set([...pins, robot])] : pins.filter((name) => name !== robot);
    setPins(next);
    localStorage.setItem(PINS, JSON.stringify(next));
  }
  return { pins, toggle };
}

function RobotMenu({ robot, pinned, onPin }: { robot: string; pinned: boolean; onPin: (on: boolean) => void }) {
  const { t } = useTranslation();
  const { user } = useSession();
  const client = useQueryClient();
  const navigate = useNavigate();
  const [confirm, setConfirm] = useState(false);
  const role = user?.role || "manager";
  const canDelete = role === "developer" || role === "operator" || role === "admin";
  const name = robotName(robot);
  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button variant="ghost" size="icon-sm" aria-label={t("fleet.actionsFor", { name })}>
            <MoreHorizontal />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuItem onSelect={() => onPin(!pinned)}>
            {pinned ? <PinOff /> : <Pin />}
            {pinned ? t("fleet.unpin") : t("fleet.pin")}
          </DropdownMenuItem>
          {canDelete && (
            <DropdownMenuItem variant="destructive" onSelect={() => setConfirm(true)}>
              <Trash2 />
              {t("fleet.delete")}
            </DropdownMenuItem>
          )}
        </DropdownMenuContent>
      </DropdownMenu>
      <AlertDialog open={confirm} onOpenChange={setConfirm}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t("fleet.deleteTitle", { name })}</AlertDialogTitle>
            <AlertDialogDescription>{t("fleet.deleteBody")}</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{t("common.cancel")}</AlertDialogCancel>
            <AlertDialogAction
              variant="destructive"
              onClick={() =>
                void api
                  .removeRobot(robot)
                  .then(() => {
                    toast(t("fleet.deleted", { name }));
                    onPin(false);
                    void navigate({ to: "/fleet" });
                    void client.invalidateQueries({ queryKey: ["fleet"] });
                  })
                  .catch((error: Error) => toast.error(t("fleet.couldNotDelete", { name, message: error.message })))
              }
            >
              {t("fleet.delete")}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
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
  const params = useParams({ strict: false }) as { robot?: string };
  const selected = robots.find((robot) => robot.robot === params.robot || robot.drivers.includes(params.robot || "") || robot.ip === params.robot);
  const navigate = useNavigate();
  const extras = [tally.failed ? t("fleet.stoppedAfterErrors", { count: tally.failed }) : "", tally.queued ? t("fleet.queued", { count: tally.queued }) : ""].filter(Boolean);
  const { pins, toggle } = usePins();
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
    </>
  );
  const menu = (robot: Robot) => <RobotMenu robot={robot.robot} pinned={pins.includes(robot.robot)} onPin={(on) => toggle(robot.robot, on)} />;

  return (
    <div className="h-full overflow-auto">
      <PageHeader
        title={fleet.isLoading ? t("fleet.loading") : fleet.isError ? t("fleet.loadError") : t("fleet.runningTitle", { running: tally.running, total: tally.total })}
        subtitle={fleet.isError ? undefined : extras.join(", ") || t("fleet.noExceptions")}
        actions={<AddRobot />}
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
            const status = robot.active_driver?.status || robot.last_finished?.status;
            return (
              <li key={robot.ip} className="border-b px-4 py-3">
                <div className="flex min-h-10 items-center justify-between gap-3">
                  <div>{label(robot)}</div>
                  <div className="flex items-center gap-1">
                    <DriverBadge status={status} runId={robot.active_driver?.run_id || robot.last_finished?.run_id} started={robot.active_driver?.started_at} />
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
            <TableHead>{t("common.driver")}</TableHead>
            <TableHead>{t("fleet.lastRuns", { count: wells })}</TableHead>
            <TableHead>{t("fleet.tickets7d")}</TableHead>
            <TableHead className="w-10"><span className="sr-only">{t("fleet.actions")}</span></TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {shown.map((robot) => {
            const name = robotName(robot.robot);
            const status = robot.active_driver?.status || robot.last_finished?.status;
            return (
              <TableRow key={robot.ip}>
                <TableCell>{label(robot)}</TableCell>
                {tier === "wide" && <TableCell>{robot.reachable ? t("common.yes") : t("common.no")}</TableCell>}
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
                    <StyledText desktopStyle="bodyDefaultRegular" className="text-muted-foreground">{t("common.none")}</StyledText>
                  )}
                </TableCell>
                <TableCell>{menu(robot)}</TableCell>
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
  const { t } = useTranslation();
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
      <OddCard robot={robot.robot} />
      <div className="mt-4 flex flex-wrap gap-2">
        {canStart && robot.drivers.length > 0 && (
          <Select value={mode} onValueChange={(value) => setMode(value as DriverMode)}>
            <SelectTrigger className="w-56 bg-card" aria-label={t("fleet.schedule")}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="24/7">{t("fleet.allDay")}</SelectItem>
              <SelectItem value="12/7">{t("fleet.twelveHours")}</SelectItem>
            </SelectContent>
          </Select>
        )}
        {canStart &&
          robot.drivers.map((script) => (
            <PrimaryButton
              key={script}
              onClick={() =>
                void api.start(script, mode).then(() => {
                  toast(t("fleet.started", { name: robotName(script), mode }));
                  void client.invalidateQueries({ queryKey: ["fleet"] });
                }).catch((error: Error) => toast.error(t("fleet.couldNotStart", { name: robotName(script), message: error.message })))
              }
            >
              {t("fleet.start", { name: robotName(script) })}
            </PrimaryButton>
          ))}
        {canStop && robot.active_driver && (
          <StopDriver runId={robot.active_driver.run_id} label={robotName(robot.robot)} onStopped={() => void client.invalidateQueries({ queryKey: ["fleet"] })} />
        )}
        <SecondaryButton
          onClick={() =>
            void navigate({
              to: "/chat/$conversationId",
              params: { conversationId: newId() },
              search: { draft: t("fleet.askDraft", { name: robotName(robot.robot) }) },
            })
          }
        >
          {t("fleet.askAbout")}
        </SecondaryButton>
      </div>
      <StyledText desktopStyle="bodyLargeSemiBold" as="h3" className="mt-6 mb-2">{t("fleet.protocolRuns")}</StyledText>
      <div className="grid gap-1">
        {protocolRuns.map((run) => (
          <ListItem key={run.id} type={run.status === "error" ? "error" : "default"} padding="0.75rem 1rem" justifyContent="space-between" alignItems="center">
            <div className="min-w-0">
              <Link to="/runs/robot/$robot/$runId" params={{ robot: robot.robot, runId: run.id! }} className="line-clamp-2 break-words font-semibold text-primary">
                {run.protocolName || t("common.unknownProtocol")}
              </Link>
              <StyledText desktopStyle="captionRegular" className="nums text-muted-foreground">
                {wellWord(run.status)} · {localTime(run.startedAt || run.createdAt)}
              </StyledText>
            </div>
            {run.protocolId && <ProtocolDownload robot={robot.robot} runId={run.id!} />}
          </ListItem>
        ))}
        {!protocolRuns.length && <StyledText desktopStyle="bodyDefaultRegular" className="text-muted-foreground">{t("fleet.noProtocolRuns")}</StyledText>}
      </div>
      <StyledText desktopStyle="bodyLargeSemiBold" as="h3" className="mt-6 mb-2">{t("fleet.driverRuns")}</StyledText>
      {robot.drivers.length === 0 ? (
        <StyledText desktopStyle="bodyDefaultRegular" className="text-muted-foreground">{t("fleet.noDriverScript")}</StyledText>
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
        {!runs.data?.runs.length && <StyledText desktopStyle="bodyDefaultRegular" className="text-muted-foreground">{t("fleet.noDriverRuns")}</StyledText>}
      </div>
      )}
    </div>
  );
}
