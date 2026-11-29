/** Walk-in and same-day intake: quote first (changes nothing), then book. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"

import { api } from "@/lib/api/client"
import type { BookIn, Booked, Quote, QuoteIn, QuotePart, VehicleModel } from "@/lib/api/types"
import { useSession } from "@/lib/session"

export function useVehicles() {
  const sid = useSession((s) => s.sessionId)
  return useQuery({
    queryKey: ["intake-vehicles", sid],
    queryFn: () => api.get<VehicleModel[]>("/api/intake/vehicles"),
    enabled: !!sid,
    staleTime: Infinity,
  })
}

export function useQuoteVisit(storeId: string) {
  return useMutation({ mutationFn: (body: QuoteIn) => api.post<Quote>(`/api/stores/${storeId}/intake/quote`, body) })
}

export function useBookVisit(storeId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: BookIn) => api.post<Booked>(`/api/stores/${storeId}/intake/book`, body),
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: ["board"] })
      void qc.invalidateQueries({ queryKey: ["actions"] })
      void qc.invalidateQueries({ queryKey: ["agents"] })
    },
  })
}

export const PART_STATUS: Record<QuotePart["status"], { label: string; tone: "ok" | "info" | "warn" | "danger" }> = {
  on_shelf: { label: "On the shelf", tone: "ok" },
  transfer: { label: "Transfer", tone: "info" },
  order: { label: "Order", tone: "warn" },
  unavailable: { label: "No source today", tone: "danger" },
}

/** One-tap starting points for the concern box (the advisor can type anything). */
export const CONCERN_CHIPS = ["Oil change", "Brakes grinding", "Check engine light", "Battery won't start", "Tire rotation", "A/C not cold"]
