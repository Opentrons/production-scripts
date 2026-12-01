import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import { createColumnHelper, flexRender, getCoreRowModel, useReactTable } from "@tanstack/react-table";
import { lazy, Suspense, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Chip, InfoScreen } from "@opentrons/components";
import { CHIP } from "../components/DriverBadge";
import { PageHeader } from "../components/PageHeader";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "../lib/api";
import { driverTone, driverWord, WELL_STATUSES, wellWord } from "../lib/status";
import { localTime } from "../lib/time";
import type { AnyRun, WellStatus } from "../lib/types";
import { robotName } from "../lib/robot";

const RunChart = lazy(() => import("./RunChart").then((mod) => ({ default: mod.RunChart })));
const columnsHelper = createColumnHelper<AnyRun>();
const LIMIT = 100;

function tone(run: AnyRun): WellStatus {
  return run.kind === "robot" ? (WELL_STATUSES.includes(run.status as WellStatus) ? (run.status as WellStatus) : "unknown") : driverTone(run.status);
}

function word(run: AnyRun): string {
  return run.kind === "robot" ? wellWord(tone(run)) : driverWord(run.status);
}

export function RunsPage() {
  const { t } = useTranslation();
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
      columnsHelper.accessor("robot", { header: t("common.robot"), cell: (info) => robotName(info.getValue()) }),
      columnsHelper.accessor("protocol", { header: t("common.protocol"), cell: (info) => info.getValue() || <span className="text-muted-foreground">—</span> }),
      columnsHelper.accessor("status", {
        header: t("common.status"),
        cell: (info) => {
          const run = info.row.original;
          const live = tone(run) === "live";
          return (
            <span className="inline-flex">
              <Chip type={CHIP[tone(run)]} text={word(run)} chipSize="small" background pulseIcon={live} hasIcon={live || tone(run) === "error"} />
            </span>
          );
        },
      }),
      columnsHelper.accessor("created_at", { header: t("common.started"), cell: (info) => <span className="nums">{localTime(info.getValue() || "")}</span> }),
      columnsHelper.accessor("id", { header: t("common.run"), cell: (info) => <span className="font-mono">{info.getValue().slice(0, 8)}</span> }),
      columnsHelper.accessor("driver_run_id", {
        header: t("common.driver"),
        cell: (info) => {
          const id = info.getValue();
          if (!id) return <span className="text-muted-foreground">—</span>;
          return (
            <Link to="/runs/$runId" params={{ runId: id }} onClick={(event) => event.stopPropagation()} className="rounded bg-muted px-1.5 py-0.5 text-[12px] font-semibold text-primary">
              {t("runs.driverLink", { id: id.slice(0, 8) })}
            </Link>
          );
        },
      }),
    ],
    [t],
  );
  const table = useReactTable({ data: rows, columns, getCoreRowModel: getCoreRowModel() });
  const navigate = useNavigate();
  const open = (run: AnyRun) =>
    void (run.kind === "robot"
      ? navigate({ to: "/runs/robot/$robot/$runId", params: { robot: run.robot, runId: run.id } })
      : navigate({ to: "/runs/$runId", params: { runId: run.id } }));

  return (
    <div className="h-full overflow-auto">
      <PageHeader title={t("runs.title")} subtitle={t("runs.subtitle")} help="runs" />
      <div className="px-6 py-5">
      <div className="flex gap-2">
        <Input value={robot} onChange={(event) => setRobot(event.target.value)} placeholder={t("runs.robotPlaceholder")} className="max-w-40 bg-card" />
        <Select value={status || "any"} onValueChange={(value) => setStatus(value === "any" ? "" : value)}>
          <SelectTrigger className="w-44 bg-card" aria-label={t("common.status")}>
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="any">{t("runs.anyStatus")}</SelectItem>
            {WELL_STATUSES.map((item) => (
              <SelectItem key={item} value={item}>
                {wellWord(item)}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Select value={source || "any"} onValueChange={(value) => setSource(value === "any" ? "" : value)}>
          <SelectTrigger className="w-44 bg-card" aria-label={t("runs.source")}>
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="any">{t("runs.anySource")}</SelectItem>
            <SelectItem value="driver">{t("runs.driverOnly")}</SelectItem>
            <SelectItem value="manual">{t("runs.manualOnly")}</SelectItem>
          </SelectContent>
        </Select>
      </div>
      {runs.isLoading && <Skeleton className="mt-4 h-40 w-full" />}
      {!rows.length && !runs.isLoading && (
        <div className="mt-4 overflow-hidden rounded-lg">
          <InfoScreen content={t("runs.empty")} subContent={t("runs.emptyHint")} backgroundColor="var(--white)" />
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
            <TableRow
              key={row.id}
              tabIndex={0}
              className="cursor-pointer focus-visible:bg-muted/50 focus-visible:outline-none"
              onClick={() => open(row.original)}
              onKeyDown={(event) => {
                if (event.target === event.currentTarget && (event.key === "Enter" || event.key === " ")) {
                  event.preventDefault();
                  open(row.original);
                }
              }}
            >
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
