import { useQuery } from "@tanstack/react-query"

import { api } from "@/lib/api/client"
import type { Bay, Health, Persona, Store, Technician } from "@/lib/api/types"
import { useSession } from "@/lib/session"

export const qk = {
  health: ["health"] as const,
  personas: ["personas"] as const,
  stores: (sid: string | null) => ["stores", sid] as const,
  bays: (sid: string | null, store: string) => ["bays", sid, store] as const,
  techs: (sid: string | null, store: string) => ["techs", sid, store] as const,
}

export function useHealth() {
  return useQuery({ queryKey: qk.health, queryFn: () => api.get<Health>("/api/health"), staleTime: 30_000 })
}

export function usePersonas() {
  return useQuery({
    queryKey: qk.personas,
    queryFn: () => api.get<Persona[]>("/api/personas"),
    staleTime: Infinity,
  })
}

export function useStores() {
  const sid = useSession((s) => s.sessionId)
  return useQuery({ queryKey: qk.stores(sid), queryFn: () => api.get<Store[]>("/api/stores"), enabled: !!sid })
}

export function useBays(storeId: string) {
  const sid = useSession((s) => s.sessionId)
  return useQuery({
    queryKey: qk.bays(sid, storeId),
    queryFn: () => api.get<Bay[]>(`/api/stores/${storeId}/bays`),
    enabled: !!sid,
  })
}

export function useTechnicians(storeId: string) {
  const sid = useSession((s) => s.sessionId)
  return useQuery({
    queryKey: qk.techs(sid, storeId),
    queryFn: () => api.get<Technician[]>(`/api/stores/${storeId}/technicians`),
    enabled: !!sid,
  })
}
