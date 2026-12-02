import i18n from "i18next";
import { initReactI18next } from "react-i18next";
import en from "./locales/en.json";
import zhCN from "./locales/zh-CN.json";

export const LOCALES = ["en", "zh-CN"] as const;
export type Locale = (typeof LOCALES)[number];

const STORAGE_KEY = "abr-locale";

export function preferredLocale(): Locale {
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (saved === "en" || saved === "zh-CN") return saved;
  } catch {
    /* private mode */
  }
  const lang = typeof navigator === "undefined" ? "" : navigator.language.toLowerCase();
  return lang.startsWith("zh") ? "zh-CN" : "en";
}

void i18n.use(initReactI18next).init({
  resources: {
    en: { translation: en },
    "zh-CN": { translation: zhCN },
  },
  lng: preferredLocale(),
  fallbackLng: "en",
  interpolation: { escapeValue: false },
  returnNull: false,
});

function apply(lng: string) {
  const locale: Locale = lng.toLowerCase().startsWith("zh") ? "zh-CN" : "en";
  if (typeof document !== "undefined") document.documentElement.lang = locale;
  try {
    localStorage.setItem(STORAGE_KEY, locale);
  } catch {
    /* private mode */
  }
}

i18n.on("languageChanged", apply);
apply(i18n.language);

export function setLocale(locale: Locale) {
  void i18n.changeLanguage(locale);
}

export function roleLabel(role: string | undefined): string {
  if (role === "manager" || role === "developer" || role === "operator" || role === "admin") {
    return i18n.t(`roles.${role}`);
  }
  return role || "";
}

export default i18n;
