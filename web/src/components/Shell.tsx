import { useQuery } from "@tanstack/react-query";
import { Suspense } from "react";
import { Link, Outlet, useNavigate, useRouterState } from "@tanstack/react-router";
import { Icon, ListItem, SecondaryButton, StyledText, type IconName } from "@opentrons/components";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { CommandDialog, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from "@/components/ui/command";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Sidebar, SidebarContent, SidebarFooter, SidebarGroup, SidebarGroupAction, SidebarGroupContent, SidebarGroupLabel, SidebarHeader, SidebarMenu, SidebarMenuBadge, SidebarMenuButton, SidebarMenuItem, SidebarProvider, SidebarTrigger } from "@/components/ui/sidebar";
import { plateCount, useTier } from "@/hooks/use-tier";
import { api } from "../lib/api";
import { elapsed } from "../lib/time";
import type { AgentInstance } from "../lib/types";
import { useLiveFeed } from "../live";
import { useSession } from "../session";
import { roleLabel } from "../i18n";
import { LanguageSwitch } from "./LanguageSwitch";
import { RunWell, wellLabel } from "./RunWell";
import { plateWells } from "./RunPlate";
import { robotName } from "../lib/robot";

const NAV: Array<{ to: string; label: string; icon: IconName }> = [
  { to: "/chat", label: "nav.chat", icon: "chat" },
  { to: "/fleet", label: "nav.fleet", icon: "flex-robot" },
  { to: "/runs", label: "nav.runs", icon: "ot-run" },
  { to: "/settings", label: "nav.settings", icon: "gear" },
];

const TABS = NAV.filter((item) => item.to !== "/runs" && item.to !== "/settings");

export function Shell() {
  const { t } = useTranslation();
  const { user } = useSession();
  const path = useRouterState({ select: (state) => state.location.pathname });
  const live = useLiveFeed(!!user);
  const fleet = useQuery({ queryKey: ["fleet"], queryFn: api.fleet, refetchInterval: live.connected === "open" ? false : 5000 });
  const agents = useQuery({ queryKey: ["agents"], queryFn: api.agents, refetchInterval: live.connected === "open" ? false : 5000 });
  const conversations = useQuery({ queryKey: ["conversations"], queryFn: api.conversations, enabled: !!user });
  const running = useQuery({ queryKey: ["agents-live"], queryFn: async () => [] as AgentInstance[], enabled: false });
  const [palette, setPalette] = useState(false);
  const [sheetOpen, setSheetOpen] = useState(false);
  const [liveOpen, setLiveOpen] = useState(() => localStorage.getItem("abr-live-open") === "1");
  const tier = useTier();
  const phone = tier === "phone";
  const liveDocked = tier === "wide" || tier === "desk";
  const [railOpen, setRailOpen] = useState(tier === "wide");
  useEffect(() => setRailOpen(tier === "wide"), [tier]);
  const liveAgents = (running.data?.length ? running.data : agents.data?.agents.flatMap((agent) => agent.instances.filter((item) => item.alive))) || [];

  function toggleLive() {
    const next = !liveOpen;
    setLiveOpen(next);
    localStorage.setItem("abr-live-open", next ? "1" : "0");
  }

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setPalette(true);
      }
      if ((event.metaKey || event.ctrlKey) && event.key === "/") {
        event.preventDefault();
        document.getElementById("composer")?.focus();
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const livePanel = (
    <div className="h-full overflow-auto bg-card p-4">
      <div className="flex items-center justify-between">
        <StyledText desktopStyle="headingSmallBold" as="h2">{t("shell.live")}</StyledText>
        {liveDocked && (
          <button type="button" aria-label={t("shell.closeLive")} className="rounded-md p-1 text-muted-foreground hover:bg-secondary hover:text-foreground" onClick={toggleLive}>
            <Icon name="close" size="1rem" />
          </button>
        )}
      </div>
      {live.connected === "down" && <StyledText desktopStyle="captionRegular" className="text-muted-foreground">{t("shell.reconnecting")}</StyledText>}
      <StyledText desktopStyle="captionSemiBold" as="h3" className="mt-4 mb-2 block text-muted-foreground uppercase">{t("shell.agents")}</StyledText>
      <div className="grid gap-1">
        {liveAgents.length === 0 && <StyledText desktopStyle="bodyDefaultRegular" className="text-muted-foreground">{t("shell.noAgent")}</StyledText>}
        {liveAgents.map((item) => (
          <ListItem key={`${item.agent}-${item.id}`} type="default" padding="0.5rem 0.75rem" justifyContent="space-between">
            <StyledText desktopStyle="bodyDefaultSemiBold">{item.agent}</StyledText>
            <StyledText desktopStyle="bodyDefaultRegular" className="nums text-muted-foreground">{elapsed(item.started_at)}</StyledText>
          </ListItem>
        ))}
      </div>
      <StyledText desktopStyle="captionSemiBold" as="h3" className="mt-5 mb-2 block text-muted-foreground uppercase">{t("shell.fleet")}</StyledText>
      <ul className="grid gap-2">
        {(fleet.data || []).map((robot) => (
          <li key={robot.ip} className="flex items-center gap-2">
            <StyledText desktopStyle="captionSemiBold" className="w-14">{robotName(robot.robot)}</StyledText>
            <span className="flex gap-0.5">
              {plateWells(robot.protocol_runs || [], Math.min(8, plateCount(tier))).map((run, index) => (
                <RunWell key={run?.id || index} status={run?.status || "unknown"} size={16} label={wellLabel(robotName(robot.robot), run?.protocolName, run?.status || "unknown", "")} />
              ))}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );

  return (
    <SidebarProvider
      open={railOpen}
      onOpenChange={setRailOpen}
      className="h-svh overflow-hidden"
      style={{ "--sidebar-width": "240px", "--sidebar-width-icon": "56px" } as React.CSSProperties}
    >
      {!phone && <Sidebar collapsible="icon" className="border-r-0">
        <SidebarHeader className="flex flex-row items-center gap-2 px-3 py-4 text-white">
          <Icon name="ot-logo" size="1.5rem" className="shrink-0 group-data-[collapsible=icon]:hidden" />
          <StyledText desktopStyle="bodyLargeSemiBold" className="group-data-[collapsible=icon]:hidden">ABR</StyledText>
          <SidebarTrigger className="ml-auto text-sidebar-foreground hover:bg-sidebar-accent hover:text-white" />
        </SidebarHeader>
        <SidebarContent>
          <SidebarGroup>
            <SidebarGroupContent>
              <SidebarMenu>
                {NAV.map((item) => (
                  <SidebarMenuItem key={item.to}>
                    <SidebarMenuButton asChild isActive={path === item.to || path.startsWith(`${item.to}/`)} className="h-10 data-[active=true]:font-semibold data-[active=true]:text-white">
                      <Link to={item.to}>
                        <Icon name={item.icon} size="1.25rem" />
                        <span>{t(item.label)}</span>
                      </Link>
                    </SidebarMenuButton>
                  </SidebarMenuItem>
                ))}
              </SidebarMenu>
            </SidebarGroupContent>
          </SidebarGroup>
          <SidebarGroup className="min-h-0 flex-1 group-data-[collapsible=icon]:hidden">
            <SidebarGroupLabel className="text-sidebar-foreground/70">{t("shell.chats")}</SidebarGroupLabel>
            <SidebarGroupAction asChild title={t("shell.newChat")} className="text-sidebar-foreground hover:bg-sidebar-accent hover:text-white">
              <Link to="/chat" aria-label={t("shell.newChat")}>
                <Icon name="plus" size="1rem" />
              </Link>
            </SidebarGroupAction>
            <SidebarGroupContent className="min-h-0 overflow-y-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
              <SidebarMenu>
                {conversations.data?.length === 0 && (
                  <StyledText desktopStyle="captionRegular" className="px-2 py-1 text-sidebar-foreground/70">{t("shell.noChats")}</StyledText>
                )}
                {(conversations.data || []).map((item) => (
                  <SidebarMenuItem key={item.id}>
                    <SidebarMenuButton asChild isActive={path === `/chat/${item.id}`} className="h-8 data-[active=true]:font-semibold data-[active=true]:text-white">
                      <Link to="/chat/$conversationId" params={{ conversationId: item.id }} search={{ draft: "" }} title={item.title || t("shell.untitled")}>
                        <span aria-hidden className="size-1.5 shrink-0 rounded-full bg-current opacity-60" />
                        <span className="truncate">{item.title || t("shell.untitled")}</span>
                      </Link>
                    </SidebarMenuButton>
                  </SidebarMenuItem>
                ))}
              </SidebarMenu>
            </SidebarGroupContent>
          </SidebarGroup>
          {liveDocked && (
            <SidebarGroup className="mt-auto shrink-0">
              <SidebarGroupContent>
                <SidebarMenu>
                  <SidebarMenuItem>
                    <SidebarMenuButton isActive={liveOpen} aria-pressed={liveOpen} onClick={toggleLive} className="h-10 data-[active=true]:font-semibold data-[active=true]:text-white">
                      <Icon name="connection-status" size="1.25rem" />
                      <span>{liveOpen ? t("shell.hideLive") : t("shell.showLive")}</span>
                    </SidebarMenuButton>
                    {liveAgents.length > 0 && <SidebarMenuBadge className="nums top-2.5 rounded-full bg-primary text-white">{liveAgents.length}</SidebarMenuBadge>}
                  </SidebarMenuItem>
                </SidebarMenu>
              </SidebarGroupContent>
            </SidebarGroup>
          )}
        </SidebarContent>
        <SidebarFooter className="border-t border-sidebar-border px-4 py-3 group-data-[collapsible=icon]:hidden">
          <StyledText desktopStyle="bodyDefaultSemiBold" className="text-white">{user?.name}</StyledText>
          <StyledText desktopStyle="captionRegular" className="text-sidebar-foreground">{roleLabel(user?.role)}</StyledText>
          <LanguageSwitch className="mt-3 h-8 w-full border-sidebar-border bg-transparent text-white" />
        </SidebarFooter>
      </Sidebar>}
      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
        {!liveDocked && (
        <div className="flex h-12 shrink-0 items-center gap-2 bg-sidebar px-3 text-white">
          <Icon name="ot-logo" size="1.25rem" />
          <StyledText desktopStyle="bodyLargeSemiBold">ABR</StyledText>
          <LanguageSwitch className="ml-auto h-8 w-28 border-white/20 bg-transparent text-white" />
          <SecondaryButton onClick={() => setSheetOpen(true)}>
            {t("shell.live")}
          </SecondaryButton>
        </div>
        )}
        {!liveDocked ? (
          <main className="min-h-0 flex-1 overflow-auto">
            <Suspense fallback={<p className="p-6 text-muted-foreground">{t("common.loading")}</p>}>
              <Outlet />
            </Suspense>
          </main>
        ) : (
          <div className="flex min-h-0 flex-1">
            <main className="h-full min-h-0 min-w-0 flex-1 overflow-auto">
              <Suspense fallback={<p className="p-6 text-muted-foreground">{t("common.loading")}</p>}>
                <Outlet />
              </Suspense>
            </main>
            <aside
              aria-label={t("shell.live")}
              aria-hidden={!liveOpen}
              inert={!liveOpen}
              className={`shrink-0 overflow-hidden transition-[width] duration-200 ease-out motion-reduce:transition-none ${liveOpen ? "w-[340px] border-l" : "w-0"}`}
            >
              <div className="h-full w-[340px]">{livePanel}</div>
            </aside>
          </div>
        )}
        {phone && (
          <nav aria-label={t("shell.primary")} className="grid shrink-0 grid-cols-2 border-t bg-card pb-[env(safe-area-inset-bottom)]">
            {TABS.map((item) => {
              const active = path === item.to || path.startsWith(`${item.to}/`);
              return (
                <Link
                  key={item.to}
                  to={item.to}
                  aria-current={active ? "page" : undefined}
                  className={`flex h-14 flex-col items-center justify-center gap-0.5 text-[12px] ${active ? "font-semibold text-primary" : "text-muted-foreground"}`}
                >
                  <Icon name={item.icon} size="1.25rem" />
                  {t(item.label)}
                </Link>
              );
            })}
          </nav>
        )}
      </div>
      <Sheet open={sheetOpen && !liveDocked} onOpenChange={setSheetOpen}>
        <SheetContent className={phone ? "w-full max-w-none sm:max-w-none" : "w-[min(100%,420px)]"}>
          <SheetHeader className="sr-only">
            <SheetTitle>{t("shell.live")}</SheetTitle>
          </SheetHeader>
          {livePanel}
        </SheetContent>
      </Sheet>
      <Palette open={palette} onOpenChange={setPalette} />
    </SidebarProvider>
  );
}

function Palette({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const fleet = useQuery({ queryKey: ["fleet"], queryFn: api.fleet });
  const conversations = useQuery({ queryKey: ["conversations"], queryFn: api.conversations });

  function go(to: string) {
    onOpenChange(false);
    void navigate({ to });
  }

  return (
    <CommandDialog open={open} onOpenChange={onOpenChange}>
      <CommandInput placeholder={t("shell.jump")} />
      <CommandList>
        <CommandEmpty>{t("shell.noMatches")}</CommandEmpty>
        <CommandGroup heading={t("shell.actions")}>
          <CommandItem onSelect={() => go("/chat")}>{t("shell.newConversation")}</CommandItem>
        </CommandGroup>
        <CommandGroup heading={t("shell.robots")}>
          {(fleet.data || []).map((robot) => robot.robot).map((id) => (
            <CommandItem key={id} onSelect={() => go(`/fleet/${id}`)}>{robotName(id)}</CommandItem>
          ))}
        </CommandGroup>
        <CommandGroup heading={t("shell.conversations")}>
          {(conversations.data || []).map((item) => (
            <CommandItem key={item.id} onSelect={() => go(`/chat/${item.id}`)}>{item.title || t("shell.untitled")}</CommandItem>
          ))}
        </CommandGroup>
      </CommandList>
    </CommandDialog>
  );
}
