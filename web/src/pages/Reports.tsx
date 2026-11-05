import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useDeferredValue, useState } from "react";
import { useTranslation } from "react-i18next";
import { InfoScreen } from "@opentrons/components";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { ArtifactCard, ArtifactPanel } from "../components/Artifacts";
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
  const fleet = useQuery({ queryKey: ["fleet"], queryFn: api.fleet });
  const robots = [...new Set([...(fleet.data || []).map((row) => row.robot), ...(docs.data || []).flatMap((row) => row.tags)])].sort((a, b) =>
    a.localeCompare(b, undefined, { numeric: true }),
  );
  const rows = (docs.data || []).filter((row) => !picked.length || row.tags.some((tag) => picked.includes(tag)));
  const toggle = (robot: string) => setPicked((now) => (now.includes(robot) ? now.filter((item) => item !== robot) : [...now, robot]));

  return (
    <div className="relative flex h-full">
      <div className="min-w-0 flex-1 overflow-auto">
        <PageHeader title={t("reports.title")} subtitle={t("reports.subtitle")} />
        <div className="px-6 py-5">
          <Input value={query} onChange={(event) => setQuery(event.target.value)} placeholder={t("reports.search")} className="max-w-md bg-card" />
          <div className="mt-3 flex flex-wrap gap-1.5" role="group" aria-label={t("reports.robots")}>
            {robots.map((robot) => (
              <button key={robot} type="button" aria-pressed={picked.includes(robot)} onClick={() => toggle(robot)}>
                <Badge variant={picked.includes(robot) ? "default" : "outline"} className="cursor-pointer">
                  {robotName(robot)}
                </Badge>
              </button>
            ))}
            {picked.length > 0 && (
              <button type="button" className="text-[12px] text-muted-foreground hover:underline" onClick={() => setPicked([])}>
                {t("reports.clear")}
              </button>
            )}
          </div>
          {docs.isLoading && <Skeleton className="mt-4 h-40 w-full" />}
          {!rows.length && !docs.isLoading && (
            <div className="mt-4 overflow-hidden rounded-lg">
              <InfoScreen content={t("reports.empty")} subContent={t("reports.emptyHint")} backgroundColor="var(--white)" />
            </div>
          )}
          <ul className="mt-4 grid gap-2">
            {rows.map((row) => (
              <li key={row.id} className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <ArtifactCard artifact={row} active={open?.id === row.id} onOpen={setOpen} />
                <div className="flex min-w-0 flex-col gap-1 text-[12px] text-muted-foreground">
                  <div className="flex flex-wrap gap-1">
                    {row.tags.map((tag) => (
                      <Badge key={tag} variant="secondary">{robotName(tag)}</Badge>
                    ))}
                  </div>
                  <span>
                    <span className="nums">{localTime(row.created_at)}</span>
                    {" · "}
                    <Link to="/chat/$conversationId" params={{ conversationId: row.conversation_id }} search={{ draft: "" }} className="hover:underline">
                      {row.conversation_title || t("shell.untitled")}
                    </Link>
                  </span>
                </div>
              </li>
            ))}
          </ul>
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
