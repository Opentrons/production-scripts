import i18n from "../i18n";

export type Repeat = "daily" | "weekdays" | "weekends" | "days" | "monthly" | "custom";

/** What the schedule pickers show. days are 0–6 with 0 as Sunday, like cron. */
export type Schedule = { repeat: Repeat; days: number[]; hour: number; minute: number; monthDay: number; cron: string };

export const REPEATS: Repeat[] = ["daily", "weekdays", "weekends", "days", "monthly", "custom"];
export const WEEK = [1, 2, 3, 4, 5, 6, 0];
const PRESET_DAYS: Partial<Record<Repeat, number[]>> = { daily: WEEK, weekdays: [1, 2, 3, 4, 5], weekends: [6, 0] };

export const DEFAULT_SCHEDULE: Schedule = { repeat: "weekdays", days: [1, 2, 3, 4, 5], hour: 8, minute: 0, monthDay: 1, cron: "0 8 * * 1-5" };

function same(a: number[], b: number[]): boolean {
  return a.length === b.length && a.every((day) => b.includes(day));
}

/** The repeat a set of weekdays reads as: a preset when it matches one, otherwise specific days. */
export function repeatFor(days: number[]): Repeat {
  return (["daily", "weekdays", "weekends"] as Repeat[]).find((repeat) => same(PRESET_DAYS[repeat]!, days)) || "days";
}

export function presetDays(repeat: Repeat): number[] | undefined {
  return PRESET_DAYS[repeat];
}

export function toCron(schedule: Schedule): string {
  const { repeat, days, hour, minute } = schedule;
  if (repeat === "custom") return schedule.cron.trim();
  if (repeat === "monthly") return `${minute} ${hour} ${schedule.monthDay} * *`;
  if (repeat === "weekdays") return `${minute} ${hour} * * 1-5`;
  const sorted = [...days].sort((a, b) => a - b);
  return `${minute} ${hour} * * ${sorted.length === 7 ? "*" : sorted.join(",")}`;
}

function integer(text: string, lo: number, hi: number): number | null {
  if (!/^\d+$/.test(text)) return null;
  const value = Number(text);
  return value >= lo && value <= hi ? value : null;
}

function weekdays(text: string): number[] | null {
  const found = new Set<number>();
  for (const part of text.split(",")) {
    const [a, b = a] = part.split("-");
    const lo = integer(a, 0, 7);
    const hi = integer(b, 0, 7);
    if (lo === null || hi === null || lo > hi) return null;
    for (let day = lo; day <= hi; day += 1) found.add(day % 7);
  }
  return [...found];
}

/** The pickers for a cron. A cron the pickers cannot show opens as custom, so nothing is lost. */
export function fromCron(cron: string | null): Schedule {
  if (!cron) return DEFAULT_SCHEDULE;
  const custom = { ...DEFAULT_SCHEDULE, repeat: "custom" as const, cron };
  const fields = cron.trim().split(/\s+/);
  if (fields.length !== 5) return custom;
  const [min, hr, dom, month, dow] = fields;
  const minute = integer(min, 0, 59);
  const hour = integer(hr, 0, 23);
  if (minute === null || hour === null || month !== "*") return custom;
  const base = { ...DEFAULT_SCHEDULE, hour, minute, cron };
  if (dow === "*") {
    if (dom === "*") return { ...base, repeat: "daily", days: WEEK };
    const monthDay = integer(dom, 1, 31);
    return monthDay === null ? custom : { ...base, repeat: "monthly", monthDay };
  }
  const days = dom === "*" ? weekdays(dow) : null;
  return days?.length ? { ...base, repeat: repeatFor(days), days } : custom;
}

export function scheduleValid(schedule: Schedule): boolean {
  if (schedule.repeat === "custom") return schedule.cron.trim().split(/\s+/).length === 5;
  return schedule.repeat === "monthly" || schedule.days.length > 0;
}

export function timeLabel(hour: number, minute: number): string {
  return new Intl.DateTimeFormat(i18n.language, { hour: "numeric", minute: "2-digit" }).format(new Date(2024, 0, 1, hour, minute));
}

export function twelveHour(): boolean {
  const cycle = new Intl.DateTimeFormat(i18n.language, { hour: "numeric" }).resolvedOptions().hourCycle;
  return cycle === "h11" || cycle === "h12";
}

/** "AM" or "PM" in the current language. */
export function periodLabel(pm: boolean): string {
  const parts = new Intl.DateTimeFormat(i18n.language, { hour: "numeric", hour12: true }).formatToParts(new Date(2024, 0, 1, pm ? 13 : 1));
  return parts.find((part) => part.type === "dayPeriod")?.value || (pm ? "PM" : "AM");
}

/** Short weekday name. 2023-01-01 was a Sunday. */
export function dayLabel(day: number, width: "short" | "long" = "short"): string {
  return new Intl.DateTimeFormat(i18n.language, { weekday: width }).format(new Date(2023, 0, 1 + day));
}

export function describe(schedule: Schedule): string {
  const time = timeLabel(schedule.hour, schedule.minute);
  switch (schedule.repeat) {
    case "custom":
      return i18n.t("schedule.describeCustom", { cron: schedule.cron.trim() });
    case "monthly":
      return i18n.t("schedule.describeMonthly", { day: schedule.monthDay, time });
    case "days":
      return i18n.t("schedule.describeDays", { days: WEEK.filter((day) => schedule.days.includes(day)).map((day) => dayLabel(day)).join(", "), time });
    default:
      return i18n.t(`schedule.describe_${schedule.repeat}`, { time });
  }
}

export function describeCron(cron: string): string {
  return describe(fromCron(cron));
}

/** The next start after now, in this browser's time zone. Null for a custom cron. */
export function nextRun(schedule: Schedule, now = new Date()): Date | null {
  if (schedule.repeat === "custom" || !scheduleValid(schedule)) return null;
  for (let offset = 0; offset < 400; offset += 1) {
    const when = new Date(now.getFullYear(), now.getMonth(), now.getDate() + offset, schedule.hour, schedule.minute);
    const fits = schedule.repeat === "monthly" ? when.getDate() === schedule.monthDay : schedule.days.includes(when.getDay());
    if (fits && when > now) return when;
  }
  return null;
}
