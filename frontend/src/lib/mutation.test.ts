import { describe, expect, it, vi } from "vitest"

import { whenDone } from "./mutation"

describe("whenDone", () => {
  it("reports success and failure whatever happened to the component", async () => {
    const ok = vi.fn()
    const bad = vi.fn()
    whenDone(Promise.resolve(7), ok, bad)
    whenDone(Promise.reject(new Error("nope")), ok, bad)
    await new Promise((r) => setTimeout(r, 0))
    expect(ok).toHaveBeenCalledWith(7)
    expect(bad).toHaveBeenCalledWith(expect.objectContaining({ message: "nope" }))
  })
})
