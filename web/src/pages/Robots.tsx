import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Banner, InfoScreen, StyledText } from "@opentrons/components";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { PageHeader } from "../components/PageHeader";
import { api } from "../lib/api";
import { robotName } from "../lib/robot";
import { ago } from "../lib/time";

export function RobotsPage() {
  const { t } = useTranslation();
  const robots = useQuery({ queryKey: ["robots"], queryFn: api.robots });
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState("recent");
  const needle = query.trim().toLowerCase();
  const all = robots.data || [];
  const shown = all
    .filter((robot) => !needle || [robotName(robot.robot), robot.ip, robot.model || ""].some((text) => text.toLowerCase().includes(needle)))
    .sort((a, b) => (sort === "recent" && (b.last_chat_at || "").localeCompare(a.last_chat_at || "")) || a.robot.localeCompare(b.robot, undefined, { numeric: true }));

  return (
    <div className="h-full overflow-auto">
      <PageHeader title={t("robots.title")} subtitle={t("robots.subtitle")} />
      <div className="mx-auto max-w-5xl px-4 py-5 md:px-6">
        <div className="flex gap-2">
          <Input type="search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder={t("robots.search")} aria-label={t("robots.search")} className="max-w-sm bg-card" />
          <Select value={sort} onValueChange={setSort}>
            <SelectTrigger className="ml-auto w-44 bg-card" aria-label={t("robots.sort")}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="recent">{t("robots.sortRecent")}</SelectItem>
              <SelectItem value="name">{t("robots.sortName")}</SelectItem>
            </SelectContent>
          </Select>
        </div>
        {robots.isError && <Banner type="error" marginTop="1rem">{(robots.error as Error).message}</Banner>}
        {robots.isLoading && <Skeleton className="mt-4 h-32 w-full" />}
        {robots.isSuccess && !all.length && (
          <div className="mt-4 grid justify-items-center gap-3 overflow-hidden rounded-lg">
            <InfoScreen content={t("robots.empty")} subContent={t("robots.emptyHint")} backgroundColor="var(--white)" />
            <Link to="/fleet" className="font-semibold text-primary hover:underline">{t("robots.goToFleet")}</Link>
          </div>
        )}
        {all.length > 0 && !shown.length && (
          <StyledText desktopStyle="bodyDefaultRegular" className="mt-4 text-muted-foreground">{t("robots.noMatch", { query: query.trim() })}</StyledText>
        )}
        <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {shown.map((robot) => (
            <Link
              key={robot.robot}
              to="/robots/$robot"
              params={{ robot: robot.robot }}
              className="flex min-h-32 flex-col gap-1 rounded-xl border bg-card p-4 transition-colors hover:border-primary/40"
            >
              <span className="flex items-center gap-2">
                <span
                  role="img"
                  aria-label={robot.reachable ? t("robots.online") : t("robots.offline")}
                  className={`size-2 shrink-0 rounded-full ${robot.reachable ? "bg-completed" : "bg-idle"}`}
                />
                <StyledText desktopStyle="bodyLargeSemiBold" className="truncate">{robotName(robot.robot)}</StyledText>
              </span>
              <StyledText desktopStyle="bodyDefaultRegular" className="truncate text-muted-foreground">{robot.model || robot.ip}</StyledText>
              <StyledText desktopStyle="captionRegular" className="nums mt-auto text-muted-foreground">
                {[t("robots.noteCount", { count: robot.note_count }), t("robots.chatCount", { count: robot.chat_count }), ago(robot.last_chat_at)].filter(Boolean).join(" · ")}
              </StyledText>
            </Link>
          ))}
        </div>
      </div>
    </div>
  );
}
