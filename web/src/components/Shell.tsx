import { useQuery } from "@tanstack/react-query";
import { Suspense } from "react";
import { Link, Outlet, useNavigate, useRouterState } from "@tanstack/react-router";
import { Icon, ListItem, StyledText, type IconName } from "@opentrons/components";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { PanelRight, PanelRightClose, Pin } from "lucide-react";
import { CommandDialog, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from "@/components/ui/command";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Sidebar, SidebarContent, SidebarFooter, SidebarGroup, SidebarGroupAction, SidebarGroupContent, SidebarGroupLabel, SidebarHeader, SidebarMenu, SidebarMenuAction, SidebarMenuButton, SidebarMenuItem, SidebarProvider, SidebarTrigger } from "@/components/ui/sidebar";
import { plateCount, useTier } from "@/hooks/use-tier";
import { api } from "../lib/api";
import { elapsed } from "../lib/time";
import type { AgentInstance } from "../lib/types";
import { useLiveFeed } from "../live";
import { LIVE_TAB, usePanel } from "../panel";
import { usePins, useSession } from "../session";
import { ResizableHandle, ResizablePanel, ResizablePanelGroup } from "@/components/ui/resizable";
import { usePanelRef } from "react-resizable-panels";
import { SidePanel } from "./SidePanel";
import { roleLabel } from "../i18n";
import { LanguageSwitch } from "./LanguageSwitch";
import { RunWell, wellLabel } from "./RunWell";
import { plateWells } from "./RunPlate";
import { robotName } from "../lib/robot";

const NAV: Array<{ to: string; label: string; icon: IconName }> = [
  { to: "/chat", label: "nav.chat", icon: "chat" },
  { to: "/fleet", label: "nav.fleet", icon: "flex-robot" },
  { to: "/runs", label: "nav.runs", icon: "ot-run" },
  { to: "/automations", label: "nav.automations", icon: "timer" },
  { to: "/reports", label: "nav.reports", icon: "folder-open" },
  { to: "/settings", label: "nav.settings", icon: "gear" },
];

const ODD_WIDTH = 620;

const TABS = NAV.filter((item) => item.to === "/chat" || item.to === "/fleet");

export function Shell() {
  const { t } = useTranslation();
  const { user, logout } = useSession();
  const path = useRouterState({ select: (state) => state.location.pathname });
  const live = useLiveFeed(!!user);
  const fleet = useQuery({ queryKey: ["fleet"], queryFn: api.fleet, refetchInterval: live.connected === "open" ? false : 5000 });
  const agents = useQuery({ queryKey: ["agents"], queryFn: api.agents, refetchInterval: live.connected === "open" ? false : 5000 });
  const conversations = useQuery({ queryKey: ["conversations"], queryFn: api.conversations, enabled: !!user });
  const chatPins = usePins("chat");
  const running = useQuery({ queryKey: ["agents-live"], queryFn: async () => [] as AgentInstance[], enabled: false });
  const [palette, setPalette] = useState(false);
  const [sheetOpen, setSheetOpen] = useState(false);
  const panel = usePanel();
  const liveOpen = panel.open;
  const side = usePanelRef();
  const tier = useTier();
  const phone = tier === "phone";
  const liveDocked = tier === "wide" || tier === "desk";
  const [railOpen, setRailOpen] = useState(tier === "wide");
  useEffect(() => setRailOpen(tier === "wide"), [tier]);
  const liveAgents = (running.data?.length ? running.data : agents.data?.agents.flatMap((agent) => agent.instances.filter((item) => item.alive))) || [];

  function toggleLive() {
    panel.setOpen(!liveOpen);
  }

  // Page chrome only — conversation titles live in Chat's own editable header.
  const title = t(NAV.find((item) => path === item.to || path.startsWith(`${item.to}/`))?.label || "nav.chat");

  const panelToggle = (
    <button
      type="button"
      aria-label={liveOpen ? t("shell.hideLive") : t("shell.showLive")}
      title={liveOpen ? t("shell.hideLive") : t("shell.showLive")}
      aria-pressed={liveOpen}
      onClick={liveDocked ? toggleLive : () => setSheetOpen(true)}
      className="relative grid size-8 place-items-center rounded-md text-muted-foreground hover:bg-secondary hover:text-foreground"
    >
      {liveDocked && liveOpen ? <PanelRightClose className="size-[18px]" /> : <PanelRight className="size-[18px]" />}
      {liveAgents.length > 0 && <span aria-hidden className="absolute top-1.5 right-1.5 size-1.5 rounded-full bg-primary" />}
    </button>
  );

  useEffect(() => {
    if (!panel.revealed) return;
    if (!liveDocked) {
      setSheetOpen(true);
      return;
    }
    // A touchscreen tab needs room; the panel may only just have mounted, so wait a frame.
    const frame = requestAnimationFrame(() => {
      const size = side.current?.getSize();
      if (size && size.inPixels < ODD_WIDTH) side.current?.resize(ODD_WIDTH);
    });
    return () => cancelAnimationFrame(frame);
  }, [panel.revealed, liveDocked, side]);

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
      <StyledText desktopStyle="headingSmallBold" as="h2" className="sr-only">{t("shell.live")}</StyledText>
      {live.connected === "down" && <StyledText desktopStyle="captionRegular" className="text-muted-foreground">{t("shell.reconnecting")}</StyledText>}
      <StyledText desktopStyle="captionSemiBold" as="h3" className="mb-2 block text-muted-foreground uppercase">{t("shell.agents")}</StyledText>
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
                {(conversations.data || [])
                  .map((item) => ({ ...item, pinned: chatPins.pins.includes(item.id) }))
                  .sort((a, b) => Number(b.pinned) - Number(a.pinned))
                  .map((item) => (
                  <SidebarMenuItem key={item.id}>
                    <SidebarMenuButton asChild isActive={path === `/chat/${item.id}`} className="h-8 data-[active=true]:font-semibold data-[active=true]:text-white">
                      <Link to="/chat/$conversationId" params={{ conversationId: item.id }} search={{ draft: "" }} title={item.title || t("shell.untitled")}>
                        <span aria-hidden className="size-1.5 shrink-0 rounded-full bg-current opacity-60" />
                        <span className="truncate">{item.title || t("shell.untitled")}</span>
                        {item.robot && <span className="ml-auto shrink-0 text-[11px] text-sidebar-foreground/60">{robotName(item.robot)}</span>}
                      </Link>
                    </SidebarMenuButton>
                    <SidebarMenuAction
                      showOnHover={!item.pinned}
                      aria-pressed={item.pinned}
                      aria-label={`${t(item.pinned ? "fleet.unpin" : "fleet.pin")}: ${item.title || t("shell.untitled")}`}
                      title={t(item.pinned ? "fleet.unpin" : "fleet.pin")}
                      onClick={() => chatPins.toggle(item.id)}
                      className="text-sidebar-foreground hover:bg-sidebar-accent hover:text-white"
                    >
                      <Pin className={item.pinned ? "fill-current" : ""} />
                    </SidebarMenuAction>
                  </SidebarMenuItem>
                ))}
              </SidebarMenu>
            </SidebarGroupContent>
          </SidebarGroup>
        </SidebarContent>
        <SidebarFooter className="border-t border-sidebar-border px-4 py-3 group-data-[collapsible=icon]:hidden">
          <StyledText desktopStyle="bodyDefaultSemiBold" className="text-white">{user?.name}</StyledText>
          <StyledText desktopStyle="captionRegular" className="text-sidebar-foreground">{roleLabel(user?.role)}</StyledText>
          <LanguageSwitch className="mt-3 h-8 w-full border-sidebar-border bg-transparent text-white" />
          <button type="button" onClick={() => void logout()} className="mt-2 h-8 rounded-md text-left text-sidebar-foreground hover:text-white">
            {t("auth.logout")}
          </button>
        </SidebarFooter>
      </Sidebar>}
      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
        {!liveDocked && (
        <div className="flex h-12 shrink-0 items-center gap-2 bg-sidebar px-3 text-white">
          <Icon name="ot-logo" size="1.25rem" />
          <StyledText desktopStyle="bodyLargeSemiBold">ABR</StyledText>
          <LanguageSwitch className="ml-auto h-8 w-28 border-white/20 bg-transparent text-white" />
          <div className="text-white [&_button]:text-white/80 [&_button:hover]:bg-white/10 [&_button:hover]:text-white">{panelToggle}</div>
        </div>
        )}
        {!liveDocked ? (
          <main className="min-h-0 flex-1 overflow-auto">
            <Suspense fallback={<p className="p-6 text-muted-foreground">{t("common.loading")}</p>}>
              <Outlet />
            </Suspense>
          </main>
        ) : (
          <>
          <header className="flex h-11 shrink-0 items-center gap-2 border-b bg-card pr-2 pl-4">
            <div id="page-title" className="flex min-w-0 items-center">
              {!path.startsWith("/chat/") && <StyledText desktopStyle="bodyDefaultSemiBold" as="h2" className="min-w-0 truncate">{title}</StyledText>}
            </div>
            <div className="ml-auto">{panelToggle}</div>
          </header>
          <ResizablePanelGroup orientation="horizontal" className="min-h-0 flex-1">
            <ResizablePanel id="main" minSize={420}>
              <main className="h-full min-h-0 min-w-0 overflow-auto">
                <Suspense fallback={<p className="p-6 text-muted-foreground">{t("common.loading")}</p>}>
                  <Outlet />
                </Suspense>
              </main>
            </ResizablePanel>
            {liveOpen && (
              <>
                <ResizableHandle className="hover:bg-primary/40" />
                <ResizablePanel id="side" panelRef={side} defaultSize={panel.active === null || panel.active === LIVE_TAB ? 320 : ODD_WIDTH} minSize={260} maxSize="75">
                  <aside aria-label={t("panel.tabs")} className="h-full">
                    <SidePanel live={livePanel} liveCount={liveAgents.length} />
                  </aside>
                </ResizablePanel>
              </>
            )}
          </ResizablePanelGroup>
          </>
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
            <SheetTitle>{t("panel.tabs")}</SheetTitle>
          </SheetHeader>
          <SidePanel live={livePanel} liveCount={liveAgents.length} />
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
