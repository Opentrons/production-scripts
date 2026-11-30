import { cn } from "cn";
import { useTranslation } from "react-i18next";
import type { CSSProperties } from "react";

const CORNERS = [0, 3, 12, 15];
const RING = [1, 2, 7, 11, 14, 13, 8, 4];
const INNER = [5, 6, 9, 10];
const TWINKLE = [7, 2, 11, 5, 14, 9, 0, 12, 3, 15, 6, 10, 13, 1, 8, 4];

type Variant = "scan" | "twinkle" | "orbit" | "pulse";

function cycleMs() {
  return parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--matrix-cycle")) || 1200;
}

function dot(idx: number, variant: Variant, rounded: boolean, cycle: number): { className?: string; style?: CSSProperties } {
  if (rounded && CORNERS.includes(idx)) return { className: "is-gap" };
  const delay = (ms: number) => ({ style: { "--d": String(Math.round(ms)) } as CSSProperties });
  if (variant === "scan") return delay((idx % 4) * (cycle / 10));
  if (variant === "twinkle") return delay(TWINKLE[idx] * (cycle / 16));
  if (variant === "orbit") {
    const k = RING.indexOf(idx);
    return k === -1 ? { style: { animation: "none" } } : delay(k * (cycle / 8));
  }
  return delay((INNER.includes(idx) ? 0 : 1) * cycle * 0.16);
}

export function MatrixLoader({ variant = "scan", rounded = false, className }: { variant?: Variant; rounded?: boolean; className?: string }) {
  const { t } = useTranslation();
  const cycle = cycleMs();
  return (
    <div className={cn("t-matrix shrink-0", className)} data-variant={variant} data-rounded={rounded} role="status" aria-label={t("common.working")}>
      {Array.from({ length: 16 }, (_, idx) => (
        <i key={idx} {...dot(idx, variant, rounded, cycle)} />
      ))}
    </div>
  );
}
