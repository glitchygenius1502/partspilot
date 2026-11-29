/** The technician's day: queries and actions for /api/tech. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"

import { api } from "@/lib/api/client"
import type { ScanOut, TechDay, TechJob } from "@/lib/api/types"
import { useSession } from "@/lib/session"

export const techKey = (sid: string | null) => ["tech-day", sid] as const

export function useTechDay() {
  const sid = useSession((s) => s.sessionId)
  return useQuery({
    queryKey: techKey(sid),
    queryFn: () => api.get<TechDay>("/api/tech/day"),
    enabled: !!sid,
    refetchInterval: 20_000, // the clock moves even when nothing is sent our way
  })
}

function useRefresh() {
  const qc = useQueryClient()
  const sid = useSession((s) => s.sessionId)
  return () => qc.invalidateQueries({ queryKey: techKey(sid) })
}

export function useJobAction(kind: "start" | "finish") {
  const refresh = useRefresh()
  return useMutation({
    mutationFn: (roId: string) => api.post<TechJob>(`/api/tech/jobs/${roId}/${kind}`),
    onSettled: refresh,
  })
}

export function useScan(roId: string) {
  const refresh = useRefresh()
  return useMutation({
    mutationFn: (code: string) => api.post<ScanOut>(`/api/tech/jobs/${roId}/scan`, { code }),
    onSuccess: (out) => {
      if (out.result === "right" || out.result === "equivalent") void refresh()
    },
  })
}

export function useBinEmpty(roId: string) {
  const refresh = useRefresh()
  return useMutation({
    mutationFn: (partNo: string) => api.post<TechJob>(`/api/tech/jobs/${roId}/bin-empty`, { part_no: partNo }),
    onSettled: refresh,
  })
}
