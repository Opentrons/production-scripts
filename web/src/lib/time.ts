import i18n from "../i18n";

export function localTime(iso: string | null | undefined): string {
  if (!iso) return i18n.t("common.unknown");
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return i18n.t("common.unknown");
  return new Intl.DateTimeFormat(i18n.language, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

export function zoneName(): string {
  return Intl.DateTimeFormat().resolvedOptions().timeZone || "local time";
}

export function elapsed(iso: string | null | undefined): string {
  if (!iso) return "";
  const start = new Date(iso).getTime();
  if (Number.isNaN(start)) return "";
  const seconds = Math.max(0, Math.floor((Date.now() - start) / 1000));
  const minutes = Math.floor(seconds / 60);
  const rest = seconds % 60;
  return `${minutes}:${String(rest).padStart(2, "0")}`;
}
