import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useContext, type ReactNode } from "react";
import { api, setCsrf, type Me } from "./api";

const Ctx = createContext<{ me: Me | null; loading: boolean; refresh: () => void }>({ me: null, loading: true, refresh: () => {} });

export function SessionProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const { data, isLoading } = useQuery({
    queryKey: ["me"], retry: false, staleTime: 60_000,
    queryFn: async () => {
      try { const me = await api<Me>("/api/me"); setCsrf(me.csrf); return me; } catch { return null; }
    },
  });
  return <Ctx.Provider value={{ me: data ?? null, loading: isLoading, refresh: () => qc.invalidateQueries() }}>{children}</Ctx.Provider>;
}

export const useSession = () => useContext(Ctx);
