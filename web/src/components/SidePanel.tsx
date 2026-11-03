import { useQuery } from "@tanstack/react-query";
import { Activity, MonitorSmartphone, PanelRightClose, Plus, SquareTerminal, X } from "lucide-react";
import { forwardRef, type ComponentProps, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { cn } from "@/lib/utils";
import { api } from "../lib/api";
import { robotName } from "../lib/robot";
import { LIVE_TAB, usePanel } from "../panel";
import { OddScreen } from "./OddScreen";

function tabIcon(tab: string, className: string) {
  return tab === LIVE_TAB ? <Activity className={className} /> : <MonitorSmartphone className={className} />;
}

function Tab({ active, icon, label, onSelect, onClose, closeLabel }: { active: boolean; icon: ReactNode; label: string; onSelect: () => void; onClose: () => void; closeLabel: string }) {
  return (
    <div
      role="tab"
      aria-selected={active}
      className={cn(
        "group flex h-full shrink-0 items-center gap-1.5 border-r pr-1 pl-3 text-[13px]",
        active ? "bg-card font-semibold text-foreground shadow-[inset_0_-2px_0_var(--primary)]" : "text-muted-foreground hover:bg-card/60 hover:text-foreground",
      )}
    >
      <button type="button" className="flex h-full items-center gap-1.5 outline-none" onClick={onSelect}>
        {icon}
        <span className="max-w-32 truncate">{label}</span>
      </button>
      <button
        type="button"
        aria-label={closeLabel}
        className={cn("rounded p-0.5 hover:bg-secondary", active ? "opacity-100" : "opacity-0 group-hover:opacity-100 focus-visible:opacity-100")}
        onClick={onClose}
      >
        <X className="size-3.5" />
      </button>
    </div>
  );
}

type TileProps = ComponentProps<"button"> & { icon: ReactNode; label: string; detail?: string };

const Tile = forwardRef<HTMLButtonElement, TileProps>(function Tile({ icon, label, detail, className, ...props }, ref) {
  return (
    <button
      ref={ref}
      type="button"
      className={cn(
        "flex h-28 w-36 flex-col items-center justify-center gap-1.5 rounded-lg border bg-card text-[14px] text-foreground shadow-xs transition-colors hover:bg-secondary disabled:pointer-events-none disabled:opacity-55 data-[state=open]:bg-secondary [&_svg]:size-5 [&_svg]:text-muted-foreground",
        className,
      )}
      {...props}
    >
      {icon}
      <span className="mt-1">{label}</span>
      <span className="h-4 text-[12px] text-muted-foreground">{detail}</span>
    </button>
  );
});

function Launcher({ liveCount }: { liveCount: number }) {
  const { t } = useTranslation();
  const panel = usePanel();
  const fleet = useQuery({ queryKey: ["fleet"], queryFn: api.fleet });
  const robots = fleet.data || [];

  return (
    <div className="flex min-h-full flex-wrap content-center items-center justify-center gap-3 p-6">
      <Tile
        icon={<Activity />}
        label={t("panel.activity")}
        detail={liveCount ? t("panel.agentsRunning", { count: liveCount }) : undefined}
        onClick={() => panel.openTab(LIVE_TAB)}
      />
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Tile
            icon={<MonitorSmartphone />}
            label={t("panel.touchscreens")}
            detail={fleet.data ? t("panel.reachable", { count: robots.filter((robot) => robot.reachable).length }) : undefined}
          />
        </DropdownMenuTrigger>
        <DropdownMenuContent align="center" className="max-h-80 w-52 overflow-y-auto">
          <DropdownMenuLabel className="text-xs text-muted-foreground">{t("panel.pickRobot")}</DropdownMenuLabel>
          {robots.map((robot) => (
            <DropdownMenuItem key={robot.robot} onSelect={() => panel.openTab(robot.robot)}>
              <span className={cn("size-2 shrink-0 rounded-full", robot.reachable ? "bg-[var(--green-50)]" : "bg-[var(--grey-40)]")} aria-hidden />
              {robotName(robot.robot)}
              <span className="ml-auto text-xs text-muted-foreground">
                {panel.tabs.includes(robot.robot) ? t("panel.isOpen") : robot.reachable ? "" : t("panel.unreachable")}
              </span>
            </DropdownMenuItem>
          ))}
          {!robots.length && <DropdownMenuItem disabled>{t("fleet.loading")}</DropdownMenuItem>}
        </DropdownMenuContent>
      </DropdownMenu>
      <Tile icon={<SquareTerminal />} label={t("panel.terminal")} detail={t("panel.soon")} disabled />
    </div>
  );
}

export function SidePanel({ live, liveCount, onClose }: { live: ReactNode; liveCount: number; onClose: () => void }) {
  const { t } = useTranslation();
  const panel = usePanel();
  const label = (tab: string) => (tab === LIVE_TAB ? t("panel.activity") : robotName(tab));

  return (
    <div className="flex h-full min-h-0 flex-col bg-card">
      <div role="tablist" aria-label={t("panel.tabs")} className="flex h-10 shrink-0 items-stretch border-b bg-secondary/60">
        <div className="flex min-w-0 flex-1 items-stretch overflow-x-auto [scrollbar-width:none]">
          {panel.tabs.map((tab) => (
            <Tab
              key={tab}
              active={panel.active === tab}
              icon={tabIcon(tab, "size-3.5")}
              label={label(tab)}
              onSelect={() => panel.select(tab)}
              onClose={() => panel.closeTab(tab)}
              closeLabel={t("panel.closeTab", { name: label(tab) })}
            />
          ))}
          <button
            type="button"
            aria-label={t("panel.newTab")}
            title={t("panel.newTab")}
            aria-pressed={panel.active === null}
            onClick={() => panel.select(null)}
            className={cn("mx-1 my-auto grid size-7 shrink-0 place-items-center rounded-md text-muted-foreground hover:bg-card hover:text-foreground", panel.active === null && "bg-card text-foreground")}
          >
            <Plus className="size-4" />
          </button>
        </div>
        <button type="button" aria-label={t("panel.hide")} title={t("panel.hide")} className="mx-1 my-auto grid size-7 shrink-0 place-items-center rounded-md text-muted-foreground hover:bg-card hover:text-foreground" onClick={onClose}>
          <PanelRightClose className="size-4" />
        </button>
      </div>
      <div role="tabpanel" className="min-h-0 flex-1 overflow-auto">
        {panel.active === null ? <Launcher liveCount={liveCount} /> : panel.active === LIVE_TAB ? live : <OddScreen key={panel.active} robot={panel.active} />}
      </div>
    </div>
  );
}
