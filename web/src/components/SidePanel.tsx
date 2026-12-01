import { useQuery } from "@tanstack/react-query";
import { Activity, ChevronRight, MonitorSmartphone, Plus, SquareTerminal, X } from "lucide-react";
import { forwardRef, type ComponentProps, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { cn } from "@/lib/utils";
import { api } from "../lib/api";
import type { HelpTopic } from "../lib/help";
import { robotName } from "../lib/robot";
import { LIVE_TAB, usePanel, type PanelTab } from "../panel";
import { FeatureHelp } from "./FeatureHelp";
import { OddScreen } from "./OddScreen";
import { TerminalTab } from "./TerminalTab";

function tabIcon(tab: PanelTab, className?: string) {
  if (tab.kind === "live") return <Activity className={className} />;
  return tab.kind === "terminal" ? <SquareTerminal className={className} /> : <MonitorSmartphone className={className} />;
}

/** "ABR2", then "ABR2 (2)" for a robot's second terminal tab. */
function useTabLabel() {
  const { t } = useTranslation();
  const { tabs } = usePanel();
  return (tab: PanelTab) => {
    if (tab.kind === "live") return t("panel.activity");
    const n = tab.kind === "terminal" ? tabs.filter((item) => item.kind === "terminal" && item.robot === tab.robot).findIndex((item) => item.id === tab.id) + 1 : 1;
    return n > 1 ? `${robotName(tab.robot)} (${n})` : robotName(tab.robot);
  };
}

function RobotMenu({ trigger, isOpen, onPick }: { trigger: ReactNode; isOpen: (robot: string) => boolean; onPick: (robot: string) => void }) {
  const { t } = useTranslation();
  const fleet = useQuery({ queryKey: ["fleet"], queryFn: api.fleet });
  const robots = fleet.data || [];
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>{trigger}</DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="max-h-80 w-52 overflow-y-auto">
        <DropdownMenuLabel className="text-xs text-muted-foreground">{t("panel.pickRobot")}</DropdownMenuLabel>
        {robots.map((robot) => (
          <DropdownMenuItem key={robot.robot} onSelect={() => onPick(robot.robot)}>
            <span className={cn("size-2 shrink-0 rounded-full", robot.reachable ? "bg-[var(--green-50)]" : "bg-[var(--grey-40)]")} aria-hidden />
            {robotName(robot.robot)}
            <span className="ml-auto text-xs text-muted-foreground">{isOpen(robot.robot) ? t("panel.isOpen") : robot.reachable ? "" : t("panel.unreachable")}</span>
          </DropdownMenuItem>
        ))}
        {!robots.length && <DropdownMenuItem disabled>{t("fleet.loading")}</DropdownMenuItem>}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function Tab({ active, icon, label, onSelect, onClose, closeLabel }: { active: boolean; icon: ReactNode; label: string; onSelect: () => void; onClose: () => void; closeLabel: string }) {
  return (
    <div
      className={cn(
        "group flex h-full shrink-0 items-center gap-1.5 border-r pr-1 pl-3 text-[13px]",
        active ? "bg-card font-semibold text-foreground shadow-[inset_0_-2px_0_var(--primary)]" : "text-muted-foreground hover:bg-card/60 hover:text-foreground",
      )}
    >
      <button type="button" role="tab" aria-selected={active} className="flex h-full items-center gap-1.5 outline-none focus-visible:underline" onClick={onSelect}>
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

type RowProps = ComponentProps<"button"> & { icon: ReactNode; label: string; detail?: string; chevron?: boolean };

const Row = forwardRef<HTMLButtonElement, RowProps>(function Row({ icon, label, detail, chevron, className, ...props }, ref) {
  return (
    <button
      ref={ref}
      type="button"
      className={cn(
        "flex h-8 w-full items-center gap-2.5 rounded-md px-2 text-left text-[14px] text-foreground hover:bg-secondary disabled:pointer-events-none disabled:text-muted-foreground data-[state=open]:bg-secondary [&_svg]:size-4 [&_svg]:shrink-0 [&_svg]:text-muted-foreground",
        className,
      )}
      {...props}
    >
      {icon}
      <span className="min-w-0 flex-1 truncate">{label}</span>
      {detail && <span className="text-[12px] text-muted-foreground">{detail}</span>}
      {chevron && <ChevronRight />}
    </button>
  );
});

function Section({ title, help, children }: { title: string; help?: HelpTopic; children: ReactNode }) {
  return (
    <section className="mb-5">
      <div className="mb-1 flex items-center gap-1 px-2">
        <h3 className="text-[12px] text-muted-foreground">{title}</h3>
        {help && <FeatureHelp topic={help} />}
      </div>
      <div className="grid">{children}</div>
    </section>
  );
}

function Home({ liveCount }: { liveCount: number }) {
  const { t } = useTranslation();
  const panel = usePanel();
  const fleet = useQuery({ queryKey: ["fleet"], queryFn: api.fleet });
  const robots = fleet.data || [];
  const label = useTabLabel();
  const reachable = fleet.data ? t("panel.reachable", { count: robots.filter((robot) => robot.reachable).length }) : undefined;
  const has = (kind: PanelTab["kind"]) => (robot: string) => panel.tabs.some((tab) => tab.kind === kind && tab.robot === robot);

  return (
    <div className="px-3 py-4">
      {panel.tabs.length > 0 && (
        <Section title={t("panel.openTabs")}>
          {panel.tabs.map((tab) => (
            <div key={tab.id} className="group relative">
              <Row icon={tabIcon(tab)} label={label(tab)} onClick={() => panel.select(tab.id)} className="pr-8" />
              <button
                type="button"
                aria-label={t("panel.closeTab", { name: label(tab) })}
                onClick={() => panel.closeTab(tab.id)}
                className="absolute top-1.5 right-1.5 rounded p-0.5 text-muted-foreground opacity-0 group-hover:opacity-100 hover:bg-card hover:text-foreground focus-visible:opacity-100"
              >
                <X className="size-3.5" />
              </button>
            </div>
          ))}
        </Section>
      )}
      <Section title={t("panel.onFleet")} help="sidePanel">
        <Row
          icon={<Activity />}
          label={t("panel.activity")}
          detail={liveCount ? t("panel.agentsRunning", { count: liveCount }) : undefined}
          onClick={() => panel.openTab(LIVE_TAB)}
        />
        <RobotMenu trigger={<Row icon={<MonitorSmartphone />} label={t("panel.touchscreens")} detail={reachable} chevron />} isOpen={has("odd")} onPick={panel.openTab} />
        <RobotMenu trigger={<Row icon={<SquareTerminal />} label={t("panel.terminal")} detail={reachable} chevron />} isOpen={has("terminal")} onPick={panel.openTerminal} />
      </Section>
    </div>
  );
}

export function SidePanel({ live, liveCount }: { live: ReactNode; liveCount: number }) {
  const { t } = useTranslation();
  const panel = usePanel();
  const label = useTabLabel();
  const active = panel.tabs.find((tab) => tab.id === panel.active);

  return (
    <div className="flex h-full min-h-0 flex-col bg-card">
      {panel.active !== null && (
        <div role="tablist" aria-label={t("panel.tabs")} className="flex h-10 shrink-0 items-stretch overflow-x-auto border-b bg-secondary/60 [scrollbar-width:none]">
          {panel.tabs.map((tab) => (
            <Tab
              key={tab.id}
              active={panel.active === tab.id}
              icon={tabIcon(tab, "size-3.5")}
              label={label(tab)}
              onSelect={() => panel.select(tab.id)}
              onClose={() => panel.closeTab(tab.id)}
              closeLabel={t("panel.closeTab", { name: label(tab) })}
            />
          ))}
          <button
            type="button"
            aria-label={t("panel.newTab")}
            title={t("panel.newTab")}
            onClick={() => panel.select(null)}
            className="mx-1 my-auto grid size-7 shrink-0 place-items-center rounded-md text-muted-foreground hover:bg-card hover:text-foreground"
          >
            <Plus className="size-4" />
          </button>
        </div>
      )}
      <div role="tabpanel" className="min-h-0 flex-1 overflow-auto">
        {!active ? <Home liveCount={liveCount} /> : active.kind === "live" ? live : active.kind === "odd" && <OddScreen key={active.id} robot={active.robot} />}
        {/* Terminals stay mounted while hidden: unmounting one ends its shell. */}
        {panel.tabs.map((tab) => tab.kind === "terminal" && <TerminalTab key={tab.id} id={tab.id} robot={tab.robot} visible={tab.id === panel.active} />)}
      </div>
    </div>
  );
}
