import { describe, expect, it } from "vitest"

import { spokenText } from "./index"

describe("spokenText", () => {
  it("keeps prices and times whole and stops after two sentences", () => {
    const reply = "Sent. Needs Nora Chen's approval: ₹2,240.50 is over the ₹2,000 limit. Ready 10:05 a.m. today. Third one."
    expect(spokenText(reply)).toBe("Sent. Needs Nora Chen's approval: ₹2,240.50 is over the ₹2,000 limit.")
  })
  it("reads the first paragraph without markdown", () => {
    expect(spokenText("**RO 4485** is short on `pads`.\n\n- Northgate has one")).toBe("RO 4485 is short on pads.")
  })
  it("splits Hindi sentences on the danda", () => {
    expect(spokenText("हो गया। ट्रांसफर भेज दिया। तीसरा।")).toBe("हो गया। ट्रांसफर भेज दिया।")
  })
})
