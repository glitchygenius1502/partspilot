import { fmtClock, fmtDuration, fmtHourTick } from "@/lib/time"

describe("time formatting", () => {
  it("formats shop clock minutes", () => {
    expect(fmtClock(450)).toBe("7:30 AM")
    expect(fmtClock(720)).toBe("12:00 PM")
    expect(fmtClock(1050)).toBe("5:30 PM")
    expect(fmtClock(0)).toBe("12:00 AM")
  })
  it("formats hour ticks and durations", () => {
    expect(fmtHourTick(780)).toBe("1p")
    expect(fmtDuration(150)).toBe("2h 30m")
    expect(fmtDuration(45)).toBe("45m")
    expect(fmtDuration(-90)).toBe("−1h 30m")
  })
})
