import i18n from "../i18n";
import type { WellStatus } from "./types";

export const WELL_STATUSES: WellStatus[] = ["completed", "error", "recovered", "live", "idle", "unknown"];

const WELL_KEY: Record<WellStatus, string> = {
  completed: "status.completed",
  error: "status.error",
  recovered: "status.recovered",
  live: "status.live",
  idle: "status.idle",
  unknown: "status.unknown",
};

export function wellWord(status: string | undefined): string {
  if (status && status in WELL_KEY) return i18n.t(WELL_KEY[status as WellStatus]);
  return i18n.t("status.unknown");
}

export function driverWord(status: string | undefined): string {
  switch (status) {
    case "running":
      return i18n.t("status.running");
    case "queued":
      return i18n.t("status.queued");
    case "failed":
      return i18n.t("status.failed");
    case "cancelled":
      return i18n.t("status.cancelled");
    case "crashed":
      return i18n.t("status.crashed");
    case "timed_out":
      return i18n.t("status.timedOut");
    case "succeeded":
      return i18n.t("status.succeeded");
    default:
      return i18n.t("status.stopped");
  }
}

export function driverTone(status: string | undefined): WellStatus {
  switch (status) {
    case "running":
    case "queued":
      return "live";
    case "failed":
    case "crashed":
    case "timed_out":
      return "error";
    case "cancelled":
    case "succeeded":
      return "idle";
    default:
      return "idle";
  }
}

export function robotStatus(robot: { active_driver: { status: string } | null; last_finished: { status: string } | null }): string {
  if (robot.active_driver) return robot.active_driver.status;
  return robot.last_finished?.status || "idle";
}
