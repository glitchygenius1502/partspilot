/** The simulator: shop clock, disruption menu, and the impact comparisons. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"

import { api } from "@/lib/api/client"
import type { ClockState, Disruption, DisruptOut, TodayOut } from "@/lib/api/types"
import { useLive } from "@/lib/live"
import { useSession } from "@/lib/session"

export const SPEEDS = [30, 60, 120, 300, 600] as const

export const simKeys = {
  disruptions: (sid: string | null) => ["disruptions", sid] as const,
  today: (sid: string | null) => ["impact-today", sid] as const,
  report: (sid: string | null) => ["impact-report", sid] as const,
}

type ClockAction =
  | { action: "play"; speed?: number }
  | { action: "pause" }
  | { action: "step"; minutes: number }
  | { action: "jump"; to: number }
  | { action: "disruptions"; on: boolean }

export function useClockControl() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: ClockAction) => api.post<ClockState>("/api/sim/clock", body),
    onSuccess: (s) => {
      useLive.setState({ clock: s.t, running: s.running, speed: s.speed, pausedFor: s.paused_for, disruptions: s.disruptions })
      if (!s.running) qc.invalidateQueries({ queryKey: ["board"] }) // a jump moves a lot at once
    },
  })
}

export function useDisruptions(enabled: boolean) {
  const sid = useSession((s) => s.sessionId)
  return useQuery({
    queryKey: simKeys.disruptions(sid),
    queryFn: () => api.get<Disruption[]>("/api/sim/disruptions"),
    enabled: !!sid && enabled,
    staleTime: 0,
  })
}

export function useInject() {
  const qc = useQueryClient()
  const sid = useSession((s) => s.sessionId)
  return useMutation({
    mutationFn: (kind: string) => api.post<DisruptOut>("/api/sim/disruptions", { kind }),
    onSettled: () => qc.invalidateQueries({ queryKey: simKeys.disruptions(sid) }),
  })
}

export function useImpactToday() {
  const sid = useSession((s) => s.sessionId)
  return useQuery({
    queryKey: simKeys.today(sid),
    queryFn: () => api.post<TodayOut>("/api/impact/today"),
    enabled: !!sid,
    staleTime: 60_000,
    retry: false,
  })
}

export interface Summary {
  n: number
  mean: number
  sd: number
  ci95: [number, number]
  p10: number
  p50: number
  p90: number
  min: number
  max: number
}

export interface ImpactReport {
  generated_at: string
  days: number
  method: string
  assumptions: { baseline: string[]; partspilot: string[]; economics: string; annualized: string; synthetic: string }
  policies: Record<"reactive" | "partspilot", Record<string, Summary>>
  delta: Record<string, Summary>
  annual_labor_gp?: { mean: number; lo: number; hi: number }
  per_day: Record<string, number>[]
}

export function useImpactReport() {
  const sid = useSession((s) => s.sessionId)
  return useQuery({
    queryKey: simKeys.report(sid),
    queryFn: () => api.get<ImpactReport>("/api/impact/report"),
    enabled: !!sid,
    staleTime: Infinity,
    retry: false,
  })
}
