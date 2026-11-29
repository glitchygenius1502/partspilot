/** The Agents panel: what each of PartsPilot's agents watches, may do, and did. */
import { useQuery } from "@tanstack/react-query"
import { create } from "zustand"

import { api } from "@/lib/api/client"
import type { AgentsView } from "@/lib/api/types"
import { useSession } from "@/lib/session"

export const useAgentsPanel = create<{ open: boolean; setOpen: (o: boolean) => void }>((set) => ({
  open: false,
  setOpen: (open) => set({ open }),
}))

const OFFICE = new Set(["service_manager", "advisor", "parts_manager"])

export function useCanSeeAgents() {
  const persona = useSession((s) => s.persona)
  return !!persona && OFFICE.has(persona.role)
}

export function useAgents(storeId: string, enabled: boolean, live = false) {
  const sid = useSession((s) => s.sessionId)
  return useQuery({
    queryKey: ["agents", sid, storeId],
    queryFn: () => api.get<AgentsView>(`/api/stores/${storeId}/agents`),
    enabled: !!sid && enabled,
    refetchInterval: live ? 2500 : false, // the panel is a live view while it's open
  })
}
