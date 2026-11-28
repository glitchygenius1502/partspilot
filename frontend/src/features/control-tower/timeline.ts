/** Pure timeline geometry and gap math for the bay board (kept separate so it's unit-testable). */
import type { Bay, RepairOrder, Technician } from "@/lib/api/types"

export const DAY_START = 420 // 7:00
export const DAY_END = 1110 // 18:30
export const MIN_GAP = 45 // shorter gaps are normal turnover between quick jobs

export const pct = (t: number) => ((t - DAY_START) / (DAY_END - DAY_START)) * 100

export interface Gap {
  bayId: string
  start: number
  end: number
}

const ACTIVE = new Set(["scheduled", "checked_in", "in_progress", "waiting_on_parts", "done"])

export function placed(ro: RepairOrder): ro is RepairOrder & { bay_id: string; start: number; end: number } {
  return ro.bay_id != null && ro.start != null && ro.end != null && ACTIVE.has(ro.status)
}

/**
 * Open windows on staffed bays: between consecutive jobs, from now on, at least MIN_GAP long.
 * A bay counts as staffed if a technician calls it home or it has work today.
 */
export function bayGaps(bays: Bay[], ros: RepairOrder[], techs: Technician[], now: number, close: number): Gap[] {
  const home = new Set(techs.filter((t) => t.available).map((t) => t.home_bay_id))
  const out: Gap[] = []
  for (const bay of bays) {
    const jobs = ros.filter((r) => placed(r) && r.bay_id === bay.id).sort((a, b) => a.start! - b.start!)
    if (!home.has(bay.id) || jobs.length === 0) continue
    for (let i = 0; i < jobs.length - 1; i++) {
      const start = Math.max(jobs[i]!.end!, now)
      const end = Math.min(jobs[i + 1]!.start!, close)
      if (end - start >= MIN_GAP) out.push({ bayId: bay.id, start, end })
    }
  }
  return out
}

export function idleHours(gaps: Gap[]): number {
  return gaps.reduce((sum, g) => sum + (g.end - g.start), 0) / 60
}
