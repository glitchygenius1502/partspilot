import { useQueryClient } from "@tanstack/react-query"
import { useNavigate } from "react-router"
import { toast } from "sonner"

import { homeFor } from "@/app/nav"
import { api } from "@/lib/api/client"
import type { Persona, SessionOut } from "@/lib/api/types"
import { disconnectLive } from "@/lib/live"
import { useSession } from "@/lib/session"
import { useUi } from "@/lib/ui"

/** Move to another seat in the same simulated day, or end the session and start over. */
export function useSeats() {
  const setSession = useSession((s) => s.set)
  const clear = useSession((s) => s.clear)
  const navigate = useNavigate()
  const qc = useQueryClient()

  async function switchTo(p: Persona) {
    try {
      const out = await api.post<SessionOut>("/api/sessions/persona", { persona_id: p.id })
      navigate(homeFor(out.persona.role)) // leave the old screen first: its queries mustn't refetch as the new seat
      setSession(out)
      useUi.setState({ viewStoreId: null })
      window.setTimeout(() => void qc.invalidateQueries(), 0)
      toast.success(`You're now ${out.persona.name}`, { description: `${out.persona.title} · same simulated day` })
    } catch (e) {
      toast.error("Couldn't switch seats", { description: e instanceof Error ? e.message : undefined })
    }
  }

  function endSession() {
    disconnectLive()
    clear()
    qc.clear()
    navigate("/start")
  }
  return { switchTo, endSession }
}
