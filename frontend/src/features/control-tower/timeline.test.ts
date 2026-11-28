import type { Bay, RepairOrder, Technician } from "@/lib/api/types"

import { bayGaps, idleHours, pct } from "./timeline"

const bay = (id: string): Bay => ({ id, store_id: "s", name: id, type: "general", equipment: [] })
const tech = (id: string, home: string): Technician =>
  ({ id, store_id: "s", name: id, level: "B", certs: [], efficiency: 1, shift: { start: 450, end: 1050, breaks: [] }, home_bay_id: home, languages: ["en"], available: true }) as Technician
const ro = (id: string, bayId: string, start: number, end: number, status = "scheduled"): RepairOrder =>
  ({ id, number: id, store_id: "s", bay_id: bayId, start, end, status, lines: [], is_flex: false }) as unknown as RepairOrder

describe("bay timeline", () => {
  it("maps the day to 0–100%", () => {
    expect(pct(420)).toBe(0)
    expect(pct(1110)).toBe(100)
  })

  it("finds open windows between jobs on staffed bays only, from now on", () => {
    const ros = [ro("a", "b1", 480, 570), ro("b", "b1", 660, 720), ro("c", "b2", 480, 540), ro("d", "b2", 560, 600)]
    const gaps = bayGaps([bay("b1"), bay("b2"), bay("b5")], ros, [tech("t1", "b1"), tech("t2", "b2")], 470, 1080)
    expect(gaps).toEqual([{ bayId: "b1", start: 570, end: 660 }]) // b2's 20-min turnover isn't idle; b5 has no one
    expect(idleHours(gaps)).toBe(1.5)
  })

  it("clips a gap to now once part of it has passed", () => {
    const ros = [ro("a", "b1", 480, 570), ro("b", "b1", 660, 720)]
    expect(bayGaps([bay("b1")], ros, [tech("t1", "b1")], 600, 1080)).toEqual([{ bayId: "b1", start: 600, end: 660 }])
  })
})
