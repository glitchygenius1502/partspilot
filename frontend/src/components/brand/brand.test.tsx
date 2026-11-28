import { render, screen } from "@testing-library/react"

import { AiAttribution } from "@/components/brand/AiMark"
import { Wordmark } from "@/components/brand/Logo"

describe("brand", () => {
  it("labels the logo for assistive tech", () => {
    render(<Wordmark />)
    expect(screen.getByRole("img", { name: "PartsPilot" })).toBeInTheDocument()
  })
  it("attributes agent output visibly", () => {
    render(<AiAttribution>Proposed by PartsPilot</AiAttribution>)
    expect(screen.getByText("Proposed by PartsPilot")).toBeInTheDocument()
  })
})
