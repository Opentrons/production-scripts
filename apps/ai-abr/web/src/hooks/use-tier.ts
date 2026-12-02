import { useSyncExternalStore } from "react";

/** Layout tiers from design.md §10. */
export type Tier = "wide" | "desk" | "tablet" | "phone";

function tierOf(width: number): Tier {
  if (width >= 1280) return "wide";
  if (width >= 1024) return "desk";
  if (width >= 768) return "tablet";
  return "phone";
}

function subscribe(callback: () => void) {
  window.addEventListener("resize", callback);
  return () => window.removeEventListener("resize", callback);
}

export function useTier(): Tier {
  return useSyncExternalStore(subscribe, () => tierOf(window.innerWidth));
}

/** Wells per plate: 12 on desktop, 8 on a bench tablet, 6 on a phone. */
export function plateCount(tier: Tier): number {
  return tier === "phone" ? 6 : tier === "tablet" ? 8 : 12;
}
