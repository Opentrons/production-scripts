import { useTranslation } from "react-i18next";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { setLocale, type Locale } from "../i18n";
import { useSession } from "../session";

const OPTIONS: Array<{ id: Locale; label: string }> = [
  { id: "en", label: "English" },
  { id: "zh-CN", label: "中文" },
];

export function LanguageSwitch({ className }: { className?: string }) {
  const { t, i18n } = useTranslation();
  const { user, savePrefs } = useSession();
  const value: Locale = i18n.language.toLowerCase().startsWith("zh") ? "zh-CN" : "en";
  return (
    <Select value={value} onValueChange={(next) => {
        setLocale(next as Locale);
        if (user) savePrefs({ locale: next as Locale });
      }}>
      <SelectTrigger aria-label={t("settings.language")} className={className}>
        <SelectValue />
      </SelectTrigger>
      <SelectContent position="popper">
        {OPTIONS.map((item) => (
          <SelectItem key={item.id} value={item.id}>
            {item.label}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}
