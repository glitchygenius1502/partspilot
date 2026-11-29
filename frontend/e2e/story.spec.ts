import { expect, test } from "@playwright/test"

import { prepare } from "./helpers"

// Story mode is also the longest end-to-end test: nine chapters across all seven seats, every
// step driving the real app. Muted, it paces by reading time.
test("story mode plays start to finish, unattended", async ({ page }) => {
  test.setTimeout(8 * 60_000)
  const errors: string[] = []
  page.on("pageerror", (e) => errors.push(e.message))
  await prepare(page)
  await page.goto("/start")
  await page.getByRole("button", { name: /Watch the story/ }).click()
  const bar = page.getByRole("region", { name: "Story mode" })
  await bar.getByRole("button", { name: "Mute narration" }).click()
  const chapters = new Set<string>()
  await expect(async () => {
    const head = (await bar.locator("span").first().textContent()) ?? ""
    chapters.add(head.split("·").pop()?.trim() ?? "")
    const caption = (await bar.locator("p").textContent()) ?? ""
    expect(caption.startsWith("Story:"), caption).toBe(false) // a step that couldn't run says so
    expect(caption).toContain("That's the story")
  }).toPass({ timeout: 7 * 60_000, intervals: [400] })
  expect(chapters.size).toBeGreaterThanOrEqual(9)
  expect(errors).toEqual([])
})
