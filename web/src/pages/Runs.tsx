import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { createColumnHelper, flexRender, getCoreRowModel, useReactTable } from "@tanstack/react-table";
import { lazy, Suspense, useMemo, useState } from "react";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { InfoScreen } from "@opentrons/components";
import { DriverBadge } from "../components/DriverBadge";
import { PageHeader } from "../components/PageHeader";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "../lib/api";
import { driverWord } from "../lib/status";
import { localTime } from "../lib/time";
import type { RunRow } from "../lib/types";
import { robotName } from "../lib/robot";

const RunChart = lazy(() => import("./RunChart").then((mod) => ({ default: mod.RunChart })));
const columnsHelper = createColumnHelper<RunRow>();

export function RunsPage() {
  const [script, setScript] = useState("");
  const [status, setStatus] = useState("");
  const query = new URLSearchParams();
  if (script) query.set("script_id", script);
  if (status) query.set("status", status);
  query.set("limit", "40");
  const runs = useQuery({ queryKey: ["runs", script, status], queryFn: () => api.runs(`?${query.toString()}`) });
  const rows = runs.data?.runs || [];
  const columns = useMemo(
    () => [
      columnsHelper.accessor("script_id", { header: "Robot", cell: (info) => robotName(info.getValue()) }),
      columnsHelper.accessor("status", { header: "Status", cell: (info) => <DriverBadge status={info.getValue()} runId={info.row.original.run_id} started={info.row.original.started_at} /> }),
      columnsHelper.accessor("created_at", { header: "Started", cell: (info) => <span className="nums">{localTime(info.row.original.started_at || info.getValue())}</span> }),
      columnsHelper.accessor("run_id", {
        header: "Run",
        cell: (info) => (
          <Link to="/runs/$runId" params={{ runId: info.getValue() }} className="font-mono font-semibold text-primary">
            {info.getValue().slice(0, 8)}
          </Link>
        ),
      }),
    ],
    [],
  );
  const table = useReactTable({ data: rows, columns, getCoreRowModel: getCoreRowModel() });

  return (
    <div className="h-full overflow-auto">
      <PageHeader title="Driver runs" subtitle="Every ABR driver run, newest first." />
      <div className="px-6 py-5">
      <div className="flex gap-2">
        <Input value={script} onChange={(event) => setScript(event.target.value)} placeholder="Robot" className="max-w-40 bg-card" />
        <Select value={status || "any"} onValueChange={(value) => setStatus(value === "any" ? "" : value)}>
          <SelectTrigger className="w-44 bg-card" aria-label="Status">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="any">Any status</SelectItem>
            {["queued", "running", "succeeded", "failed", "cancelled", "crashed", "timed_out"].map((item) => (
              <SelectItem key={item} value={item}>
                {driverWord(item)}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      {runs.isLoading && <Skeleton className="mt-4 h-40 w-full" />}
      {!rows.length && !runs.isLoading && (
        <div className="mt-4 overflow-hidden rounded-lg">
          <InfoScreen content="No runs in this filter" subContent="Start a driver from the Fleet page or widen the window." backgroundColor="var(--white)" />
        </div>
      )}
      {rows.length > 0 && (
        <Suspense fallback={<Skeleton className="mt-4 h-40 w-full" />}>
          <RunChart rows={rows} />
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
            <TableRow key={row.id}>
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
