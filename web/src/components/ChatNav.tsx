import { Link, useRouterState } from "@tanstack/react-router";
import { Icon } from "@opentrons/components";
import { ChevronRight } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { SidebarGroup, SidebarGroupContent, SidebarGroupLabel, SidebarMenu, SidebarMenuAction, SidebarMenuButton, SidebarMenuItem, SidebarMenuSub, SidebarMenuSubButton, SidebarMenuSubItem } from "@/components/ui/sidebar";
import { robotName } from "../lib/robot";
import { ago } from "../lib/time";
import type { Conversation, Robot } from "../lib/types";

const ROBOT_CHATS = 3;
const GENERAL_CHATS = 8;
const OPEN_KEY = "abr.chatNav.closed";

/** The first `limit` chats, plus the open one so the current chat is always visible. */
function visible(chats: Conversation[], limit: number, all: boolean, path: string) {
  if (all) return chats;
  return chats.filter((item, index) => index < limit || path === `/chat/${item.id}`);
}

function readClosed(): string[] {
  try {
    const saved = JSON.parse(localStorage.getItem(OPEN_KEY) || "[]");
    return Array.isArray(saved) ? saved : [];
  } catch {
    return [];
  }
}

function ChatLink({ item, nested = false, ...props }: { item: Conversation; nested?: boolean } & Omit<React.ComponentProps<"a">, "href">) {
  const { t } = useTranslation();
  const title = item.title || t("shell.untitled");
  return (
    <Link {...props} to="/chat/$conversationId" params={{ conversationId: item.id }} search={{ draft: "" }} title={title}>
      {!nested && <span aria-hidden className="size-1.5 shrink-0 rounded-full bg-current opacity-60" />}
      <span className="min-w-0 flex-1 truncate">{title}</span>
      <span className="nums shrink-0 text-[12px] font-normal text-sidebar-foreground/60">{ago(item.updated_at)}</span>
    </Link>
  );
}

function MoreToggle({ shown, total, limit, onToggle }: { shown: boolean; total: number; limit: number; onToggle: () => void }) {
  const { t } = useTranslation();
  if (total <= limit) return null;
  return (
    <button type="button" onClick={onToggle} className="h-7 rounded-md px-2 text-left text-[13px] text-sidebar-foreground/70 hover:bg-sidebar-accent hover:text-white">
      {shown ? t("common.less") : t("common.more")}
    </button>
  );
}

function RobotFolder({ robot, chats, live, path, scoped, open, onOpenChange }: {
  robot: string;
  chats: Conversation[];
  live: boolean;
  path: string;
  scoped: boolean;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const { t } = useTranslation();
  const [all, setAll] = useState(false);
  const shown = visible(chats, ROBOT_CHATS, all, path);
  const name = robotName(robot);
  return (
    <Collapsible asChild open={open} onOpenChange={onOpenChange}>
      <SidebarMenuItem>
        <CollapsibleTrigger asChild>
          <SidebarMenuButton isActive={scoped} className="h-8 data-[active=true]:font-semibold data-[active=true]:text-white">
            <ChevronRight className="transition-transform duration-150 [[data-state=open]>&]:rotate-90" />
            <Icon name="flex-robot" size="1rem" className="shrink-0" />
            <span className="min-w-0 flex-1 truncate">{name}</span>
            {live && <span aria-label={t("shell.liveRun")} title={t("shell.liveRun")} className="mr-5 size-1.5 shrink-0 rounded-full bg-primary" />}
          </SidebarMenuButton>
        </CollapsibleTrigger>
        <SidebarMenuAction asChild showOnHover title={t("shell.newRobotChat", { robot: name })} className="text-sidebar-foreground hover:text-white">
          <Link to="/chat" search={{ robot }} aria-label={t("shell.newRobotChat", { robot: name })}>
            <Icon name="plus" size="1rem" />
          </Link>
        </SidebarMenuAction>
        <CollapsibleContent>
          <SidebarMenuSub className="mr-0 pr-0">
            {chats.length === 0 && (
              <SidebarMenuSubItem>
                <SidebarMenuSubButton asChild className="text-sidebar-foreground/70">
                  <Link to="/chat" search={{ robot }}>
                    <Icon name="plus" size="0.875rem" />
                    <span>{t("shell.newChat")}</span>
                  </Link>
                </SidebarMenuSubButton>
              </SidebarMenuSubItem>
            )}
            {shown.map((item) => (
              <SidebarMenuSubItem key={item.id}>
                <SidebarMenuSubButton asChild isActive={path === `/chat/${item.id}`} className="data-[active=true]:font-semibold data-[active=true]:text-white">
                  <ChatLink item={item} nested />
                </SidebarMenuSubButton>
              </SidebarMenuSubItem>
            ))}
            <MoreToggle shown={all} total={chats.length} limit={ROBOT_CHATS} onToggle={() => setAll(!all)} />
          </SidebarMenuSub>
        </CollapsibleContent>
      </SidebarMenuItem>
    </Collapsible>
  );
}

/** Sidebar chat list: a folder per robot that has chats, then the chats that are not about one robot. */
export function ChatNav({ conversations, fleet }: { conversations: Conversation[] | undefined; fleet: Robot[] | undefined }) {
  const { t } = useTranslation();
  const path = useRouterState({ select: (state) => state.location.pathname });
  const scopedRobot = useRouterState({ select: (state) => (state.location.search as { robot?: string }).robot });
  const [closed, setClosed] = useState(readClosed);
  const [otherRobots, setOtherRobots] = useState(false);
  const [allGeneral, setAllGeneral] = useState(false);

  const list = conversations || [];
  const byRobot = new Map<string, Conversation[]>();
  for (const item of list) {
    if (item.robot) byRobot.set(item.robot, [...(byRobot.get(item.robot) || []), item]);
  }
  const fleetNames = (fleet || []).map((robot) => robot.robot);
  const names = [...fleetNames, ...[...byRobot.keys()].filter((name) => !fleetNames.includes(name))];
  const activeRobot = scopedRobot || list.find((item) => path === `/chat/${item.id}`)?.robot || undefined;
  const withChats = names.filter((name) => byRobot.has(name) || name === activeRobot);
  const without = names.filter((name) => !withChats.includes(name));
  const live = new Set((fleet || []).filter((robot) => robot.active_driver).map((robot) => robot.robot));
  const general = list.filter((item) => !item.robot);
  const shownGeneral = visible(general, GENERAL_CHATS, allGeneral, path);

  function setOpen(robot: string, open: boolean) {
    const next = open ? closed.filter((name) => name !== robot) : [...closed, robot];
    setClosed(next);
    localStorage.setItem(OPEN_KEY, JSON.stringify(next));
  }

  return (
    <div className="min-h-0 flex-1 overflow-y-auto [scrollbar-width:none] group-data-[collapsible=icon]:hidden [&::-webkit-scrollbar]:hidden">
      <SidebarGroup>
        <SidebarGroupLabel className="text-sidebar-foreground/70">{t("shell.robots")}</SidebarGroupLabel>
        <SidebarGroupContent>
          <SidebarMenu>
            {withChats.map((robot) => (
              <RobotFolder
                key={robot}
                robot={robot}
                chats={byRobot.get(robot) || []}
                live={live.has(robot)}
                path={path}
                scoped={path === "/chat" && scopedRobot === robot}
                open={robot === activeRobot || !closed.includes(robot)}
                onOpenChange={(open) => setOpen(robot, open)}
              />
            ))}
            {without.length > 0 && (
              <Collapsible asChild open={otherRobots} onOpenChange={setOtherRobots}>
                <SidebarMenuItem>
                  <CollapsibleTrigger asChild>
                    <SidebarMenuButton className="h-8 text-sidebar-foreground/70">
                      <ChevronRight className="transition-transform duration-150 [[data-state=open]>&]:rotate-90" />
                      <span>{t("shell.otherRobots", { count: without.length })}</span>
                    </SidebarMenuButton>
                  </CollapsibleTrigger>
                  <CollapsibleContent>
                    <SidebarMenuSub className="mr-0 pr-0">
                      {without.map((robot) => (
                        <SidebarMenuSubItem key={robot}>
                          <SidebarMenuSubButton asChild title={t("shell.newRobotChat", { robot: robotName(robot) })}>
                            <Link to="/chat" search={{ robot }}>
                              <Icon name="flex-robot" size="0.875rem" className="shrink-0" />
                              <span className="min-w-0 flex-1 truncate">{robotName(robot)}</span>
                              {live.has(robot) && <span aria-label={t("shell.liveRun")} className="size-1.5 shrink-0 rounded-full bg-primary" />}
                            </Link>
                          </SidebarMenuSubButton>
                        </SidebarMenuSubItem>
                      ))}
                    </SidebarMenuSub>
                  </CollapsibleContent>
                </SidebarMenuItem>
              </Collapsible>
            )}
          </SidebarMenu>
        </SidebarGroupContent>
      </SidebarGroup>
      <SidebarGroup>
        <SidebarGroupLabel className="text-sidebar-foreground/70">{t("shell.chats")}</SidebarGroupLabel>
        <SidebarGroupContent>
          <SidebarMenu>
            {conversations && general.length === 0 && (
              <p className="px-2 py-1 text-[12px] text-sidebar-foreground/70">{t("shell.noChats")}</p>
            )}
            {shownGeneral.map((item) => (
              <SidebarMenuItem key={item.id}>
                <SidebarMenuButton asChild isActive={path === `/chat/${item.id}`} className="h-8 data-[active=true]:font-semibold data-[active=true]:text-white">
                  <ChatLink item={item} />
                </SidebarMenuButton>
              </SidebarMenuItem>
            ))}
            <MoreToggle shown={allGeneral} total={general.length} limit={GENERAL_CHATS} onToggle={() => setAllGeneral(!allGeneral)} />
          </SidebarMenu>
        </SidebarGroupContent>
      </SidebarGroup>
    </div>
  );
}
