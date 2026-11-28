/** Re-planning: propose (optionally with a pinned move), apply, discard, and what-if. */
import { useMutation, useQueryClient } from "@tanstack/react-query"

import { api } from "@/lib/api/client"
import type { Plan, WhatIf } from "@/lib/api/types"

export interface PinIn {
  ro_id: string
  bay_id?: string | null
  tech_id?: string | null
  start?: number | null
}

export function useProposePlan(storeId: string) {
  return useMutation({
    mutationFn: (pins: PinIn[] = []) => api.post<Plan>(`/api/stores/${storeId}/plan`, { pins, forced: [] }),
  })
}

export function useApplyPlan() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (planId: string) => api.post<Plan>(`/api/plans/${planId}/apply`),
    onSettled: () => {
      qc.invalidateQueries({ queryKey: ["board"] })
      qc.invalidateQueries({ queryKey: ["transfers"] })
    },
  })
}

export function useDiscardPlan() {
  return useMutation({ mutationFn: (planId: string) => api.post<Plan>(`/api/plans/${planId}/discard`) })
}

export function useWhatIf(roId: string) {
  return useMutation({
    mutationFn: (body: { line_id: string; part_no: string; option_id: string }) =>
      api.post<WhatIf>(`/api/ros/${roId}/what-if`, body),
  })
}
