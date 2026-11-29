/** The lot: the map and the lot walk's updates (live: any shop change refreshes the view). */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useEffect } from "react"

import type { Tone } from "@/components/common/StatusDot"
import { api } from "@/lib/api/client"
import type { LotStage, LotUpdateIn, LotUpdateOut, LotView } from "@/lib/api/types"
import { onDelta } from "@/lib/live"
import { useSession } from "@/lib/session"

export const lotKey = (sid: string | null, store: string) => ["lot", sid, store] as const

export function useLot(storeId: string, enabled = true) {
  const sid = useSession((s) => s.sessionId)
  const qc = useQueryClient()
  useEffect(() => onDelta(() => void qc.invalidateQueries({ queryKey: lotKey(sid, storeId) })), [qc, sid, storeId])
  return useQuery({
    queryKey: lotKey(sid, storeId),
    queryFn: () => api.get<LotView>(`/api/stores/${storeId}/lot`),
    enabled: !!sid && enabled,
  })
}

export function useLotUpdate(storeId: string) {
  const qc = useQueryClient()
  const sid = useSession((s) => s.sessionId)
  return useMutation({
    mutationFn: (body: Partial<LotUpdateIn> & { stock_no: string }) =>
      api.post<LotUpdateOut>(`/api/stores/${storeId}/lot/updates`, { findings: "", ops: [], ...body }),
    onSettled: () => void qc.invalidateQueries({ queryKey: lotKey(sid, storeId) }),
  })
}

/** How each stage reads at a glance: a tone for dots and tints, and the office label. */
export const STAGE: Record<LotStage, { tone: Tone; label: string; fill: string }> = {
  front_line: { tone: "ok", label: "For sale", fill: "bg-ok/25 border-ok/50" },
  needs_recon: { tone: "warn", label: "Needs recon", fill: "bg-warn/25 border-warn/60" },
  recon_queued: { tone: "info", label: "Recon queued", fill: "bg-info/25 border-info/60" },
  in_recon: { tone: "brand", label: "In recon", fill: "bg-brand/30 border-brand/70" },
  waiting_parts: { tone: "danger", label: "Waiting on parts", fill: "bg-danger/25 border-danger/60" },
  hold: { tone: "neutral", label: "On hold", fill: "bg-fg-4/25 border-fg-4/60" },
  sold: { tone: "info", label: "Sold · delivery prep", fill: "bg-surface-3 border-info/40" },
  service: { tone: "neutral", label: "Service customer", fill: "bg-surface-3 border-border-strong" },
}

export const RECON_STAGES: LotStage[] = ["needs_recon", "recon_queued", "in_recon", "waiting_parts"]
