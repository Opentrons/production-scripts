import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useContext } from "react";
import { api } from "./lib/api";
import type { User } from "./lib/types";

type Session = {
  user: User | null;
  loading: boolean;
  refresh: () => void;
  login: (username: string, password: string) => Promise<void>;
  register: (username: string, password: string, name: string) => Promise<void>;
  logout: () => Promise<void>;
};

const SessionContext = createContext<Session>({
  user: null,
  loading: true,
  refresh: () => undefined,
  login: async () => undefined,
  register: async () => undefined,
  logout: async () => undefined,
});

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const client = useQueryClient();
  const me = useQuery({ queryKey: ["me"], queryFn: api.me, retry: false });
  // Dropping the cache on every switch keeps one person's chats from showing to the next.
  const become = (user: User | null) => {
    client.removeQueries({ predicate: (query) => query.queryKey[0] !== "me" });
    client.setQueryData(["me"], user);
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
      }}
    >
      {children}
    </SessionContext.Provider>
  );
}

export function useSession() {
  return useContext(SessionContext);
}
