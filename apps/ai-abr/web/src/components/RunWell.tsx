import i18n from "../i18n";
import type { WellStatus } from "../lib/types";
import { wellWord } from "../lib/status";

const FILL: Record<WellStatus, string> = {
  completed: "var(--completed)",
  error: "var(--error)",
  recovered: "var(--recovered)",
  live: "var(--live)",
  idle: "transparent",
  unknown: "transparent",
};

export function RunWell({
  status,
  reverse,
  notch,
  label,
  size = 20,
}: {
  status: WellStatus;
  reverse?: boolean;
  notch?: boolean;
  label: string;
  size?: number;
}) {
  const r = size / 2;
  const live = status === "live";
  const recovered = status === "recovered";
  return (
    <svg
      width={size}
      height={size}
      viewBox={`0 0 ${size} ${size}`}
      role="img"
      aria-label={label}
      className={live ? "well-live" : undefined}
    >
      <title>{label}</title>
      {status !== "unknown" && status !== "idle" && (
        <circle className={live || recovered ? "fill" : undefined} cx={r} cy={r} r={r - 1} fill={FILL[status]} />
      )}
      {recovered && <line x1={2} y1={size * 0.4} x2={size - 2} y2={size * 0.4} stroke="var(--background)" strokeWidth="1.5" />}
      {(notch || status === "error") && <circle cx={size - 4} cy={4} r={2.2} fill="white" />}
      <circle
        cx={r}
        cy={r}
        r={r - 1}
        fill="none"
        stroke="var(--muted-foreground)"
        strokeWidth="1"
        strokeDasharray={status === "unknown" ? "2 2" : undefined}
      />
      {reverse && <circle cx={r} cy={r} r={r - 3.5} fill="none" stroke="var(--foreground)" strokeWidth="1" opacity="0.55" />}
    </svg>
  );
}

export function wellLabel(robot: string, protocol: string | null | undefined, status: WellStatus, when: string): string {
  return i18n.t("robot.wellLabel", {
    robot,
    protocol: protocol || i18n.t("common.unknownProtocol"),
    status: wellWord(status),
    when,
  });
}
