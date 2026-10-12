import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import { createColumnHelper, flexRender, getCoreRowModel, useReactTable } from "@tanstack/react-table";
import { lazy, Suspense, useMemo, useState } from "react";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Chip, InfoScreen } from "@opentrons/components";
import { CHIP } from "../components/DriverBadge";
import { PageHeader } from "../components/PageHeader";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "../lib/api";
import { driverTone, driverWord, WELL_WORD } from "../lib/status";
import { localTime } from "../lib/time";
import type { AnyRun, WellStatus } from "../lib/types";
import { robotName } from "../lib/robot";

const RunChart = lazy(() => import("./RunChart").then((mod) => ({ default: mod.RunChart })));
const columnsHelper = createColumnHelper<AnyRun>();
const LIMIT = 100;

function tone(run: AnyRun): WellStatus {
  return run.kind === "robot" ? ((run.status as WellStatus) in WELL_WORD ? (run.status as WellStatus) : "unknown") : driverTone(run.status);
}

function word(run: AnyRun): string {
  return run.kind === "robot" ? WELL_WORD[tone(run)] : driverWord(run.status);
}

export function RunsPage() {
  const [robot, setRobot] = useState("");
  const [status, setStatus] = useState("");
  const [source, setSource] = useState("");
  const runs = useQuery({ queryKey: ["runs", "all"], queryFn: api.allRuns, refetchInterval: 30_000 });
  const rows = useMemo(
    () =>
      (runs.data || [])
        .filter((run) => !robot || robotName(run.robot).toLowerCase().includes(robot.toLowerCase()))
        .filter((run) => !status || tone(run) === status)
        .filter((run) => !source || (source === "driver") === Boolean(run.driver_run_id))
        .slice(0, LIMIT),
    [runs.data, robot, status, source],
  );
  const columns = useMemo(
    () => [
      columnsHelper.accessor("robot", { header: "Robot", cell: (info) => robotName(info.getValue()) }),
      columnsHelper.accessor("protocol", { header: "Protocol", cell: (info) => info.getValue() || <span className="text-muted-foreground">—</span> }),
      columnsHelper.accessor("status", {
        header: "Status",
        cell: (info) => {
          const run = info.row.original;
          const live = tone(run) === "live";
          return <Chip type={CHIP[tone(run)]} text={word(run)} chipSize="small" background pulseIcon={live} hasIcon={live || tone(run) === "error"} />;
        },
      }),
      columnsHelper.accessor("created_at", { header: "Started", cell: (info) => <span className="nums">{localTime(info.getValue() || "")}</span> }),
      columnsHelper.accessor("id", { header: "Run", cell: (info) => <span className="font-mono">{info.getValue().slice(0, 8)}</span> }),
      columnsHelper.accessor("driver_run_id", {
        header: "Driver",
        cell: (info) => {
          const id = info.getValue();
          if (!id) return <span className="text-muted-foreground">—</span>;
          return (
            <Link to="/runs/$runId" params={{ runId: id }} onClick={(event) => event.stopPropagation()} className="rounded bg-muted px-1.5 py-0.5 text-[12px] font-semibold text-primary">
              Driver · {id.slice(0, 8)}
            </Link>
          );
        },
      }),
    ],
    [],
  );
  const table = useReactTable({ data: rows, columns, getCoreRowModel: getCoreRowModel() });
  const navigate = useNavigate();
  const open = (run: AnyRun) =>
    void (run.kind === "robot"
      ? navigate({ to: "/runs/robot/$robot/$runId", params: { robot: run.robot, runId: run.id } })
      : navigate({ to: "/runs/$runId", params: { runId: run.id } }));

  return (
    <div className="h-full overflow-auto">
      <PageHeader title="Runs" subtitle="Every run on the fleet, newest first. Runs started by an ABR driver are tagged." />
      <div className="px-6 py-5">
      <div className="flex gap-2">
        <Input value={robot} onChange={(event) => setRobot(event.target.value)} placeholder="Robot" className="max-w-40 bg-card" />
        <Select value={status || "any"} onValueChange={(value) => setStatus(value === "any" ? "" : value)}>
          <SelectTrigger className="w-44 bg-card" aria-label="Status">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="any">Any status</SelectItem>
            {(Object.keys(WELL_WORD) as WellStatus[]).map((item) => (
              <SelectItem key={item} value={item}>
                {WELL_WORD[item]}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Select value={source || "any"} onValueChange={(value) => setSource(value === "any" ? "" : value)}>
          <SelectTrigger className="w-44 bg-card" aria-label="Source">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="any">Driver and manual</SelectItem>
            <SelectItem value="driver">Driver only</SelectItem>
            <SelectItem value="manual">Manual only</SelectItem>
          </SelectContent>
        </Select>
      </div>
      {runs.isLoading && <Skeleton className="mt-4 h-40 w-full" />}
      {!rows.length && !runs.isLoading && (
        <div className="mt-4 overflow-hidden rounded-lg">
          <InfoScreen content="No runs in this filter" subContent="Widen the filter, or check that the robots are reachable." backgroundColor="var(--white)" />
        </div>
      )}
      {rows.length > 0 && (
        <Suspense fallback={<Skeleton className="mt-4 h-40 w-full" />}>
          <RunChart rows={rows.map((run) => ({ status: word(run) }))} />
        </Suspense>
      )}
      {rows.length > 0 && <div className="mt-4 overflow-hidden rounded-lg bg-card"><Table>
        <TableHeader className="[&_th]:text-[12px] [&_th]:font-semibold [&_th]:text-muted-foreground">
          {table.getHeaderGroups().map((group) => (
            <TableRow key={group.id}>
              {group.headers.map((header) => (
                <TableHead key={header.id}>{flexRender(header.column.columnDef.header, header.getContext())}</TableHead>
              ))}
            </TableRow>
          ))}
        </TableHeader>
        <TableBody>
          {table.getRowModel().rows.map((row) => (
            <TableRow key={row.id} className="cursor-pointer" onClick={() => open(row.original)}>
              {row.getVisibleCells().map((cell) => (
                <TableCell key={cell.id}>{flexRender(cell.column.columnDef.cell, cell.getContext())}</TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table></div>}
      </div>
    </div>
  );
}
