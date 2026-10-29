import { Chip } from "@opentrons/components";
import { useTranslation } from "react-i18next";
import { driverTone, driverWord } from "../lib/status";
import { localTime } from "../lib/time";

export const CHIP = {
  live: "info",
  error: "error",
  recovered: "warning",
  completed: "success",
  idle: "neutral",
  unknown: "neutral",
} as const;

export function DriverBadge({
  status,
  runId,
  started,
}: {
  status: string | undefined;
  runId?: string;
  started?: string | null;
}) {
  useTranslation();
  const tone = driverTone(status);
  const word = driverWord(status);
  const title = [runId, started ? localTime(started) : ""].filter(Boolean).join(" ");
  return (
    <span title={title || word} className="inline-flex">
      <Chip type={CHIP[tone]} text={word} chipSize="small" background pulseIcon={status === "running"} hasIcon={status === "running" || tone === "error"} />
    </span>
  );
}
