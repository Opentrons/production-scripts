import type { WellStatus } from "./types";

export const WELL_WORD: Record<WellStatus, string> = {
  completed: "Completed",
  error: "Error",
  recovered: "Recovered",
  live: "Running",
  idle: "Stopped",
  unknown: "Unknown",
};

export function driverWord(status: string | undefined): string {
  switch (status) {
    case "running":
      return "Running";
    case "queued":
      return "Queued";
    case "failed":
      return "Stopped after error";
    case "cancelled":
      return "Cancelled";
    case "crashed":
      return "Crashed";
    case "timed_out":
      return "Timed out";
    case "succeeded":
      return "Stopped";
    default:
      return "Stopped";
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
