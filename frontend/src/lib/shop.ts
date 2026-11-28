/** Shop data: board, RO detail, demo script, and live-delta merging into the query cache. */
import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query"

import { api } from "@/lib/api/client"
import type { Board, RODetail, ScriptStep, WsDelta } from "@/lib/api/types"
import { useSession } from "@/lib/session"

export const shopKeys = {
  board: (sid: string | null, store: string) => ["board", sid, store] as const,
  ro: (sid: string | null, roId: string) => ["ro", sid, roId] as const,
  script: (sid: string | null) => ["script", sid] as const,
}

export function useBoard(storeId: string) {
  const sid = useSession((s) => s.sessionId)
  return useQuery({
    queryKey: shopKeys.board(sid, storeId),
    queryFn: () => api.get<Board>(`/api/stores/${storeId}/board`),
    enabled: !!sid,
  })
}

export function useRoDetail(roId: string | null) {
  const sid = useSession((s) => s.sessionId)
  return useQuery({
    queryKey: shopKeys.ro(sid, roId ?? ""),
    queryFn: () => api.get<RODetail>(`/api/ros/${roId}`),
    enabled: !!sid && !!roId,
  })
}

export function useScript() {
  const sid = useSession((s) => s.sessionId)
  return useQuery({
    queryKey: shopKeys.script(sid),
    queryFn: () => api.get<ScriptStep[]>("/api/scenario/script"),
    enabled: !!sid,
  })
}

export function useRunScriptStep() {
  const qc = useQueryClient()
  const sid = useSession((s) => s.sessionId)
  return useMutation({
    mutationFn: (stepId: string) => api.post<ScriptStep>(`/api/scenario/script/${stepId}`),
    onSuccess: (step) => {
      qc.setQueryData<ScriptStep[]>(shopKeys.script(sid), (steps) =>
        steps?.map((s) => (s.id === step.id ? step : s))
      )
    },
  })
}

const RISK_ORDER = { red: 0, amber: 1, green: 2 } as const

/** Merge one live delta into every cached board it touches; refresh affected RO details. */
export function applyDelta(qc: QueryClient, sid: string | null, delta: WsDelta) {
  for (const storeId of delta.store_ids) {
    qc.setQueryData<Board>(shopKeys.board(sid, storeId), (board) => {
      if (!board) return board
      const ros = new Map(board.repair_orders.map((r) => [r.id, r]))
      for (const ro of delta.repair_orders) if (ro.store_id === storeId) ros.set(ro.id, ro)
      const risks = new Map(board.risks.map((r) => [r.ro_id, r]))
      for (const id of delta.removed_risks) risks.delete(id)
      for (const r of delta.risks) {
        if (r.store_id !== storeId) continue
        if (r.level === "green") risks.delete(r.ro_id)
        else risks.set(r.ro_id, r)
      }
      const sorted = [...risks.values()].sort(
        (a, b) => RISK_ORDER[a.level] - RISK_ORDER[b.level] || b.cost_of_delay - a.cost_of_delay
      )
      return { ...board, clock: delta.clock, repair_orders: [...ros.values()], risks: sorted }
    })
  }
  for (const ro of delta.repair_orders) qc.invalidateQueries({ queryKey: shopKeys.ro(sid, ro.id) })
}
