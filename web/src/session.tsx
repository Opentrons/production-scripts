import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useContext } from "react";
import { api } from "./lib/api";
import type { User } from "./lib/types";

const SessionContext = createContext<{ user: User | null; loading: boolean; refresh: () => void }>({
  user: null,
  loading: true,
  refresh: () => undefined,
});

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const client = useQueryClient();
  const me = useQuery({ queryKey: ["me"], queryFn: api.me, retry: false });
  return (
    <SessionContext.Provider
      value={{
        user: me.data ?? null,
        loading: me.isLoading,
        refresh: () => void client.invalidateQueries({ queryKey: ["me"] }),
      }}
    >
      {children}
    </SessionContext.Provider>
  );
}

export function useSession() {
  return useContext(SessionContext);
}
