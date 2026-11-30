import { render, screen } from "@testing-library/react"
import { describe, expect, it, vi } from "vitest"

// The error screen's own chunk is gone (a new deploy while the tab was open).
vi.mock("@/app/shell/RouteError", () => Promise.reject(new Error("Failed to fetch dynamically imported module")))

describe("the lazy error screen", () => {
  it("still offers a reload when its own code can't load", async () => {
    const { RouteError } = await import("./LazyRouteError")
    render(<RouteError />)
    expect(await screen.findByRole("button", { name: "Reload" })).toBeTruthy()
    expect(screen.getByRole("alert").textContent).toContain("PartsPilot was updated")
  })
})
