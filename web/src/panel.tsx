import { createContext, useContext, useState } from "react";

export const LIVE_TAB = "live";

/** A live tab's id is LIVE_TAB and an odd tab's id is its robot, so each has one tab; terminal ids are unique. */
export type PanelTab = { id: string; kind: "live" | "odd" | "terminal"; robot: string };

/** `active: null` shows the launcher. The panel starts closed and stays however the user last left it. */
type Saved = { open: boolean; tabs: PanelTab[]; active: string | null };

type Panel = Saved & {
  setOpen: (open: boolean) => void;
  select: (id: string | null) => void;
  /** LIVE_TAB, or a robot id for its touchscreen. */
  openTab: (id: string) => void;
  openTerminal: (robot: string) => void;
  closeTab: (id: string) => void;
  revealed: number;
};

const KEY = "abr-panel";

/** Terminal tabs saved before this page loaded. Their shells ended with the old page. */
export const restoredTabs = new Set<string>();

function parseTab(raw: unknown): PanelTab | null {
  if (typeof raw === "string") return { id: raw, kind: raw === LIVE_TAB ? "live" : "odd", robot: raw };
  const tab = raw as Partial<PanelTab> | null;
  if (typeof tab?.id !== "string" || typeof tab.robot !== "string" || !["live", "odd", "terminal"].includes(tab.kind as string)) return null;
  return tab as PanelTab;
}

function load(): Saved {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) || "null") as { open?: boolean; tabs?: unknown[]; active?: string } | null;
    const tabs = (Array.isArray(saved?.tabs) ? saved.tabs : []).map(parseTab).filter((tab) => tab !== null);
    for (const tab of tabs) if (tab.kind === "terminal") restoredTabs.add(tab.id);
    const active = saved?.active && tabs.some((tab) => tab.id === saved.active) ? saved.active : null;
    return { open: saved?.open === true, tabs, active };
  } catch {
    return { open: false, tabs: [], active: null };
  }
}

let terminals = 0;

const PanelContext = createContext<Panel | null>(null);

export function PanelProvider({ children }: { children: React.ReactNode }) {
  const [state, setState] = useState(load);
  const [revealed, setRevealed] = useState(0);

  function update(next: (state: Saved) => Saved) {
    setState((previous) => {
      const value = next(previous);
      localStorage.setItem(KEY, JSON.stringify({ open: value.open, tabs: value.tabs, active: value.active }));
      return value;
    });
  }

  function open(tab: PanelTab) {
    update((s) => ({ open: true, tabs: s.tabs.some((item) => item.id === tab.id) ? s.tabs : [...s.tabs, tab], active: tab.id }));
    if (tab.kind !== "live") setRevealed((count) => count + 1);
  }

  const value: Panel = {
    ...state,
    revealed,
    setOpen: (isOpen) => update((s) => ({ ...s, open: isOpen })),
    select: (active) => update((s) => ({ ...s, active })),
    openTab: (id) => open({ id, kind: id === LIVE_TAB ? "live" : "odd", robot: id }),
    openTerminal: (robot) => open({ id: `term-${Date.now().toString(36)}-${++terminals}`, kind: "terminal", robot }),
    closeTab: (id) =>
      update((s) => {
        const index = s.tabs.findIndex((tab) => tab.id === id);
        const tabs = s.tabs.filter((tab) => tab.id !== id);
        const active = s.active !== id ? s.active : tabs[Math.min(index, tabs.length - 1)]?.id ?? null;
        return { ...s, tabs, active };
      }),
  };
  return <PanelContext.Provider value={value}>{children}</PanelContext.Provider>;
}

export function usePanel(): Panel {
  const panel = useContext(PanelContext);
  if (!panel) throw new Error("usePanel needs PanelProvider");
  return panel;
}
