import { createContext, useContext, useState } from "react";

export const LIVE_TAB = "live";

/** `tabs` holds LIVE_TAB and robot ids (touchscreen tabs). `active: null` shows the launcher. The panel opens on every load; hiding it lasts until reload. */
type Saved = { open: boolean; tabs: string[]; active: string | null };

type Panel = Saved & {
  setOpen: (open: boolean) => void;
  select: (tab: string | null) => void;
  openTab: (tab: string) => void;
  closeTab: (tab: string) => void;
  revealed: number;
};

const KEY = "abr-panel";

function load(): Saved {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) || "null") as Partial<Saved> | null;
    const tabs = Array.isArray(saved?.tabs) ? saved.tabs.filter((tab) => typeof tab === "string") : [];
    const active = saved?.active && tabs.includes(saved.active) ? saved.active : null;
    return { open: true, tabs, active };
  } catch {
    return { open: true, tabs: [], active: null };
  }
}

const PanelContext = createContext<Panel | null>(null);

export function PanelProvider({ children }: { children: React.ReactNode }) {
  const [state, setState] = useState(load);
  const [revealed, setRevealed] = useState(0);

  function update(next: (state: Saved) => Saved) {
    setState((previous) => {
      const value = next(previous);
      localStorage.setItem(KEY, JSON.stringify({ tabs: value.tabs, active: value.active }));
      return value;
    });
  }

  const value: Panel = {
    ...state,
    revealed,
    setOpen: (open) => update((s) => ({ ...s, open })),
    select: (active) => update((s) => ({ ...s, active })),
    openTab: (tab) => {
      update((s) => ({ open: true, tabs: s.tabs.includes(tab) ? s.tabs : [...s.tabs, tab], active: tab }));
      if (tab !== LIVE_TAB) setRevealed((count) => count + 1);
    },
    closeTab: (tab) =>
      update((s) => {
        const index = s.tabs.indexOf(tab);
        const tabs = s.tabs.filter((item) => item !== tab);
        const active = s.active !== tab ? s.active : tabs[Math.min(index, tabs.length - 1)] ?? null;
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
