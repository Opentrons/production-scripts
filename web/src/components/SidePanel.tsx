import { useQuery } from "@tanstack/react-query";
import { Activity, MonitorSmartphone, PanelRightClose, Plus, SquareTerminal, X } from "lucide-react";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSub,
  DropdownMenuSubContent,
  DropdownMenuSubTrigger,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { cn } from "@/lib/utils";
import { api } from "../lib/api";
import { robotName } from "../lib/robot";
import { LIVE_TAB, usePanel } from "../panel";
import { OddScreen } from "./OddScreen";

function Tab({ active, icon, label, onSelect, onClose, closeLabel }: { active: boolean; icon: ReactNode; label: string; onSelect: () => void; onClose?: () => void; closeLabel?: string }) {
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
      {onClose ? (
        <button
          type="button"
          aria-label={closeLabel}
          className={cn("rounded p-0.5 hover:bg-secondary", active ? "opacity-100" : "opacity-0 group-hover:opacity-100 focus-visible:opacity-100")}
          onClick={onClose}
        >
          <X className="size-3.5" />
        </button>
      ) : (
        <span className="w-1" />
      )}
    </div>
  );
}

export function SidePanel({ live, onClose }: { live: ReactNode; onClose: () => void }) {
  const { t } = useTranslation();
  const panel = usePanel();
  const fleet = useQuery({ queryKey: ["fleet"], queryFn: api.fleet });

  return (
    <div className="flex h-full min-h-0 flex-col bg-card">
      <div role="tablist" aria-label={t("panel.tabs")} className="flex h-10 shrink-0 items-stretch border-b bg-secondary/60">
        <div className="flex min-w-0 flex-1 items-stretch overflow-x-auto [scrollbar-width:none]">
          <Tab active={panel.active === LIVE_TAB} icon={<Activity className="size-3.5" />} label={t("shell.live")} onSelect={() => panel.select(LIVE_TAB)} />
          {panel.tabs.map((robot) => (
            <Tab
              key={robot}
              active={panel.active === robot}
              icon={<MonitorSmartphone className="size-3.5" />}
              label={robotName(robot)}
              onSelect={() => panel.select(robot)}
              onClose={() => panel.closeOdd(robot)}
              closeLabel={t("panel.closeTab", { name: robotName(robot) })}
            />
          ))}
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <button type="button" aria-label={t("panel.newTab")} title={t("panel.newTab")} className="mx-1 my-auto grid size-7 shrink-0 place-items-center rounded-md text-muted-foreground hover:bg-card hover:text-foreground">
                <Plus className="size-4" />
              </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="start" className="w-52">
              <DropdownMenuItem disabled>
                <SquareTerminal />
                {t("panel.terminal")}
                <span className="ml-auto text-xs text-muted-foreground">{t("panel.soon")}</span>
              </DropdownMenuItem>
              <DropdownMenuSub>
                <DropdownMenuSubTrigger>
                  <MonitorSmartphone />
                  {t("panel.odd")}
                </DropdownMenuSubTrigger>
                <DropdownMenuSubContent className="max-h-80 w-48 overflow-y-auto">
                  {(fleet.data || []).map((robot) => (
                    <DropdownMenuItem key={robot.robot} onSelect={() => panel.openOdd(robot.robot)}>
                      <span className={cn("size-2 shrink-0 rounded-full", robot.reachable ? "bg-[var(--green-50)]" : "bg-[var(--grey-40)]")} aria-hidden />
                      {robotName(robot.robot)}
                      {panel.tabs.includes(robot.robot) && <span className="ml-auto text-xs text-muted-foreground">{t("panel.isOpen")}</span>}
                    </DropdownMenuItem>
                  ))}
                  {!fleet.data?.length && <DropdownMenuItem disabled>{t("fleet.loading")}</DropdownMenuItem>}
                </DropdownMenuSubContent>
              </DropdownMenuSub>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
        <button type="button" aria-label={t("panel.hide")} title={t("panel.hide")} className="mx-1 my-auto grid size-7 shrink-0 place-items-center rounded-md text-muted-foreground hover:bg-card hover:text-foreground" onClick={onClose}>
          <PanelRightClose className="size-4" />
        </button>
      </div>
      <div role="tabpanel" className="min-h-0 flex-1">
        {panel.active === LIVE_TAB ? live : <OddScreen key={panel.active} robot={panel.active} />}
      </div>
    </div>
  );
}
