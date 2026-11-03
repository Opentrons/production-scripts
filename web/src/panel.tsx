import { createContext, useContext, useState } from "react";

export const LIVE_TAB = "live";

type Saved = { open: boolean; tabs: string[]; active: string };

type Panel = Saved & {
  setOpen: (open: boolean) => void;
  select: (tab: string) => void;
  openOdd: (robot: string) => void;
  closeOdd: (robot: string) => void;
  revealed: number;
};

const KEY = "abr-panel";

function load(): Saved {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) || "null") as Partial<Saved> | null;
    const tabs = Array.isArray(saved?.tabs) ? saved.tabs.filter((tab) => typeof tab === "string") : [];
    const active = saved?.active && tabs.includes(saved.active) ? saved.active : LIVE_TAB;
    return { open: saved?.open ?? localStorage.getItem("abr-live-open") === "1", tabs, active };
  } catch {
    return { open: false, tabs: [], active: LIVE_TAB };
  }
}

const PanelContext = createContext<Panel | null>(null);

export function PanelProvider({ children }: { children: React.ReactNode }) {
  const [state, setState] = useState(load);
  const [revealed, setRevealed] = useState(0);

  function update(next: (state: Saved) => Saved) {
    setState((previous) => {
      const value = next(previous);
      localStorage.setItem(KEY, JSON.stringify(value));
      return value;
    });
  }

  const value: Panel = {
    ...state,
    revealed,
    setOpen: (open) => update((s) => ({ ...s, open })),
    select: (active) => update((s) => ({ ...s, active })),
    openOdd: (robot) => {
      update((s) => ({ open: true, tabs: s.tabs.includes(robot) ? s.tabs : [...s.tabs, robot], active: robot }));
      setRevealed((count) => count + 1);
    },
    closeOdd: (robot) =>
      update((s) => {
        const index = s.tabs.indexOf(robot);
        const tabs = s.tabs.filter((tab) => tab !== robot);
        const active = s.active !== robot ? s.active : tabs[Math.min(index, tabs.length - 1)] || LIVE_TAB;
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
