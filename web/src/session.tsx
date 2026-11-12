import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useContext, useEffect } from "react";
import { toast } from "sonner";
import { setLocale } from "./i18n";
import { api } from "./lib/api";
import type { PinKind, Prefs, User } from "./lib/types";

type Session = {
  user: User | null;
  loading: boolean;
  refresh: () => void;
  login: (username: string, password: string) => Promise<void>;
  register: (username: string, password: string, name: string) => Promise<void>;
  logout: () => Promise<void>;
  savePrefs: (prefs: Prefs) => void;
};

const SessionContext = createContext<Session>({
  user: null,
  loading: true,
  refresh: () => undefined,
  login: async () => undefined,
  register: async () => undefined,
  logout: async () => undefined,
  savePrefs: () => undefined,
});

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const client = useQueryClient();
  const me = useQuery({ queryKey: ["me"], queryFn: api.me, retry: false });
  const locale = me.data?.prefs.locale;
  useEffect(() => {
    if (locale) setLocale(locale);
  }, [locale]);
  // Dropping the cache on every switch keeps one person's chats from showing to the next.
  const become = (user: User | null) => {
    client.removeQueries({ predicate: (query) => query.queryKey[0] !== "me" });
    client.setQueryData(["me"], user);
  };
  // ponytail: two tabs toggling pins at once is last-write-wins per pin kind.
  const savePrefs = (prefs: Prefs) => {
    client.setQueryData<User | null>(["me"], (user) =>
      user && { ...user, prefs: { ...user.prefs, ...prefs, pins: { ...user.prefs.pins, ...prefs.pins } } },
    );
    api
      .savePrefs(prefs)
      .then((user) => client.setQueryData(["me"], user))
      .catch((error: Error) => {
        toast.error(error.message);
        void client.invalidateQueries({ queryKey: ["me"] });
      });
  };
  return (
    <SessionContext.Provider
      value={{
        user: me.data ?? null,
        loading: me.isLoading,
        refresh: () => void client.invalidateQueries({ queryKey: ["me"] }),
        login: async (username, password) => become(await api.login(username, password)),
        register: async (username, password, name) => become(await api.register(username, password, name)),
        logout: async () => {
          await api.logout();
          become(null);
        },
        savePrefs,
      }}
    >
      {children}
    </SessionContext.Provider>
  );
}

export function useSession() {
  return useContext(SessionContext);
}

const LEGACY_PINS = "fleet.pins";

function legacyPins(kind: PinKind): string[] {
  if (kind !== "robot") return [];
  try {
    const saved = JSON.parse(localStorage.getItem(LEGACY_PINS) || "[]");
    return Array.isArray(saved) ? saved.filter((id) => typeof id === "string") : [];
  } catch {
    return [];
  }
}

/** Pins saved on the account. Robot pins from before accounts show until the first toggle saves them. */
export function usePins(kind: PinKind) {
  const { user, savePrefs } = useSession();
  const pins = user?.prefs.pins?.[kind] ?? legacyPins(kind);
  function toggle(id: string, on = !pins.includes(id)) {
    savePrefs({ pins: { [kind]: on ? [...new Set([...pins, id])] : pins.filter((pin) => pin !== id) } });
    if (kind === "robot") localStorage.removeItem(LEGACY_PINS);
  }
  return { pins, toggle };
}
