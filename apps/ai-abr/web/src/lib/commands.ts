import i18n from "../i18n";
import type { RobotCommand, RobotRunRecord } from "./types";

export function words(text: string | null | undefined): string {
  const plain = String(text || "unknown").replace(/[-_/]/g, " ").replace(/([a-z])([A-Z])/g, "$1 $2").toLowerCase();
  const titled = plain.charAt(0).toUpperCase() + plain.slice(1);
  const key = `terms.${plain}`;
  const translated = i18n.t(key, { defaultValue: "" });
  return translated && translated !== key ? translated : titled;
}

export function duration(start: string | null | undefined, end: string | null | undefined): string {
  if (!start) return "—";
  const ms = (end ? new Date(end).getTime() : Date.now()) - new Date(start).getTime();
  if (!Number.isFinite(ms) || ms < 0) return "—";
  const seconds = Math.round(ms / 1000);
  if (seconds < 60) return i18n.t("common.seconds", { count: seconds });
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return i18n.t("common.minutes", { minutes, seconds: seconds % 60 });
  return i18n.t("common.hours", { hours: Math.floor(minutes / 60), minutes: minutes % 60 });
}

export function location(value: unknown, name: Namers): string {
  if (!value || typeof value !== "object") return String(value ?? "—");
  const where = value as Record<string, string>;
  if (where.slotName) return i18n.t("common.slot", { slot: where.slotName });
  if (where.addressableAreaName) return words(where.addressableAreaName);
  if (where.moduleId) return i18n.t("common.onName", { name: name.module(where.moduleId) });
  if (where.labwareId) return i18n.t("common.onName", { name: name.labware(where.labwareId) });
  return i18n.t("common.offDeck");
}

type Namers = ReturnType<typeof namers>;

export function namers(run: RobotRunRecord) {
  const labware = new Map((run.labware || []).map((item) => [item.id, item.displayName || words(item.loadName)]));
  const pipettes = new Map((run.pipettes || []).map((item) => [item.id, `${words(item.pipetteName)} (${item.mount})`]));
  const modules = new Map((run.modules || []).map((item) => [item.id, words(item.model)]));
  return {
    labware: (id: string) => labware.get(id) || id.slice(0, 8),
    pipette: (id: string) => pipettes.get(id) || id.slice(0, 8),
    module: (id: string) => modules.get(id) || id.slice(0, 8),
  };
}

export function commandLabel(command: RobotCommand, name: Namers): string {
  const p = command.params as Record<string, unknown>;
  const bits: string[] = [];
  if (typeof p.message === "string") bits.push(`"${p.message}"`);
  if (typeof p.volume === "number") bits.push(`${p.volume} µL`);
  if (typeof p.flowRate === "number") bits.push(`${p.flowRate} µL/s`);
  if (typeof p.wellName === "string" && typeof p.labwareId === "string") bits.push(i18n.t("common.wellOfLabware", { well: p.wellName, labware: name.labware(p.labwareId) }));
  else if (typeof p.labwareId === "string") bits.push(name.labware(p.labwareId));
  if (typeof p.loadName === "string") bits.push(words(p.loadName));
  if (typeof p.model === "string") bits.push(words(p.model));
  if (p.newLocation) bits.push(i18n.t("common.toPlace", { place: location(p.newLocation, name) }));
  else if (p.location && command.commandType.startsWith("load")) bits.push(i18n.t("common.inPlace", { place: location(p.location, name) }));
  if (typeof p.moduleId === "string") bits.push(name.module(p.moduleId));
  for (const key of ["celsius", "rpm", "seconds"] as const) {
    if (typeof p[key] === "number") bits.push(`${p[key]}${key === "celsius" ? " °C" : key === "rpm" ? " rpm" : "s"}`);
  }
  if (typeof p.pipetteId === "string" && !command.commandType.startsWith("load")) bits.push(name.pipette(p.pipetteId));
  return [words(command.commandType), ...bits].join(" · ");
}
