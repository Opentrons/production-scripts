import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useDeferredValue, useState } from "react";
import { useTranslation } from "react-i18next";
import { InfoScreen } from "@opentrons/components";
import { ChevronDownIcon, FileCodeIcon, FileTextIcon } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuCheckboxItem, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { cn } from "@/lib/utils";
import { ArtifactPanel } from "../components/Artifacts";
import { PageHeader } from "../components/PageHeader";
import { api } from "../lib/api";
import { robotName } from "../lib/robot";
import { localTime } from "../lib/time";
import type { ArtifactRef } from "../lib/types";

export function ReportsPage() {
  const { t } = useTranslation();
  const [query, setQuery] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const [open, setOpen] = useState<ArtifactRef | null>(null);
  const q = useDeferredValue(query.trim());
  const docs = useQuery({ queryKey: ["artifacts", q], queryFn: () => api.artifacts(q) });
  const robots = [...new Set([...picked, ...(docs.data || []).flatMap((row) => row.tags)])].sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
  const rows = (docs.data || []).filter((row) => !picked.length || row.tags.some((tag) => picked.includes(tag)));
  const toggle = (robot: string) => setPicked((now) => (now.includes(robot) ? now.filter((item) => item !== robot) : [...now, robot]));
  const label = !picked.length ? t("reports.allRobots") : picked.length === 1 ? robotName(picked[0]) : t("reports.robotCount", { count: picked.length });

  return (
    <div className="relative flex h-full">
      <div className="min-w-0 flex-1 overflow-auto">
        <PageHeader title={t("reports.title")} subtitle={t("reports.subtitle")} help="reports" />
        <div className="px-6 py-5">
          <div className="flex gap-2">
            <Input value={query} onChange={(event) => setQuery(event.target.value)} placeholder={t("reports.search")} className="max-w-md bg-card" />
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button variant="outline" className="w-44 justify-between bg-card font-normal" aria-label={t("reports.robots")}>
                  {label}
                  <ChevronDownIcon className="size-4 opacity-50" />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="start" className="max-h-80 w-44">
                {robots.map((robot) => (
                  <DropdownMenuCheckboxItem key={robot} checked={picked.includes(robot)} onCheckedChange={() => toggle(robot)} onSelect={(event) => event.preventDefault()}>
                    {robotName(robot)}
                  </DropdownMenuCheckboxItem>
                ))}
                {picked.length > 0 && (
                  <>
                    <DropdownMenuSeparator />
                    <DropdownMenuItem onSelect={() => setPicked([])}>{t("reports.clear")}</DropdownMenuItem>
                  </>
                )}
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
          {docs.isLoading && <Skeleton className="mt-4 h-40 w-full" />}
          {!rows.length && !docs.isLoading && (
            <div className="mt-4 overflow-hidden rounded-lg">
              <InfoScreen content={t("reports.empty")} subContent={t("reports.emptyHint")} backgroundColor="var(--white)" />
            </div>
          )}
          {rows.length > 0 && (
            <div className="mt-4 overflow-hidden rounded-lg bg-card">
              <Table>
                <TableHeader className="[&_th]:text-[12px] [&_th]:font-semibold [&_th]:text-muted-foreground">
                  <TableRow>
                    <TableHead>{t("reports.document")}</TableHead>
                    <TableHead>{t("reports.robots")}</TableHead>
                    <TableHead>{t("reports.chat")}</TableHead>
                    <TableHead>{t("reports.created")}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {rows.map((row) => {
                    const Icon = row.filename ? FileCodeIcon : FileTextIcon;
                    return (
                      <TableRow key={row.id} className={cn("cursor-pointer", open?.id === row.id && "bg-muted/50")} onClick={() => setOpen(row)}>
                        <TableCell className="max-w-80">
                          <button
                            type="button"
                            onClick={(event) => {
                              event.stopPropagation();
                              setOpen(row);
                            }}
                            className="flex w-full items-center gap-2 rounded-sm text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                          >
                            <Icon className="size-4 shrink-0 text-muted-foreground" />
                            <span className="truncate font-medium">{row.title}</span>
                          </button>
                        </TableCell>
                        <TableCell>
                          <span className="flex flex-wrap gap-1">
                            {row.tags.length ? row.tags.map((tag) => <Badge key={tag} variant="secondary">{robotName(tag)}</Badge>) : <span className="text-muted-foreground">—</span>}
                          </span>
                        </TableCell>
                        <TableCell className="max-w-56 truncate">
                          <Link to="/chat/$conversationId" params={{ conversationId: row.conversation_id }} onClick={(event) => event.stopPropagation()} className="text-muted-foreground hover:text-foreground hover:underline">
                            {row.conversation_title || t("shell.untitled")}
                          </Link>
                        </TableCell>
                        <TableCell className="nums whitespace-nowrap text-muted-foreground">{localTime(row.created_at)}</TableCell>
                      </TableRow>
                    );
                  })}
                </TableBody>
              </Table>
            </div>
          )}
        </div>
      </div>
      {open && (
        <aside className="absolute inset-0 z-20 bg-background p-3 lg:static lg:w-[46%] lg:max-w-2xl lg:shrink-0 lg:border-l">
          <ArtifactPanel key={open.id} artifact={open} onClose={() => setOpen(null)} />
        </aside>
      )}
    </div>
  );
}
