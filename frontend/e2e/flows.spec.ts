import { expect, test } from "@playwright/test"

import { SEATS, api, prepare, seat, switchSeat } from "./helpers"

test("landing to a seat: the way in is obvious", async ({ page }) => {
  await prepare(page)
  await page.goto("/")
  await expect(page.getByRole("heading", { name: "Keep every bay earning." })).toBeVisible()
  await expect(page.getByRole("button", { name: /Watch the story/ })).toBeVisible()
  await page.getByRole("link", { name: /Launch the live demo/ }).first().click()
  await expect(page).toHaveURL(/\/start$/)
  await expect(page.getByRole("list", { name: "Personas" }).getByRole("button")).toHaveCount(7)
  await page.keyboard.press("1")
  await expect(page).toHaveURL(/\/app\/control-tower/)
})

test("manager: a shortage caught at booking, the transfer, a re-plan and its undo", async ({ page }) => {
  await seat(page, SEATS.manager)
  const inbox = page.locator('[data-tour="inbox"]')
  await page.getByRole("button", { name: "Demo moments" }).click()
  await page.getByRole("menuitem", { name: /Online booking/ }).click()
  await expect(page.locator('[data-tour="radar"]')).toContainText("4485")
  await inbox.getByRole("button", { name: "Approve request" }).click()
  await expect(page.getByText("Request sent").first()).toBeVisible()
  await page.getByRole("button", { name: "Re-plan day" }).click()
  await page.getByRole("button", { name: "Approve plan" }).click()
  const undo = inbox.getByRole("button", { name: /^Undo: Re-plan/ }).first()
  await expect(undo).toBeVisible()
  await undo.click()
  await expect(page.getByText("Undone").first()).toBeVisible()
})

test("walk-in: quote the work, parts and slot, then book it", async ({ page }) => {
  await seat(page, SEATS.manager)
  await page.getByRole("button", { name: "New walk-in" }).click()
  await page.getByLabel("What's going on?").fill("Brakes grinding when stopping")
  await page.getByRole("button", { name: /Check bays/ }).click()
  await expect(page.getByText("Read as: front brake pads.")).toBeVisible()
  await page.getByLabel("First name").fill("Jordan")
  await page.getByRole("button", { name: /^Book for/ }).click()
  await expect(page.getByText("RO 5001 booked")).toBeVisible()
  await expect(page).toHaveURL(/ro=ro-do-5001/)
})

test("technician: report a finding hands-free (typed here) and confirm it", async ({ page }) => {
  await seat(page, SEATS.tech)
  await expect(page).toHaveURL(/\/tech/)
  await page.locator('[data-tour="tech-report"]').click()
  await page.getByLabel("Or type it").fill("RO 4460: the water pump is leaking")
  await page.getByRole("button", { name: "Send" }).click()
  await page.getByRole("button", { name: "Add to RO 4460" }).click()
  await expect(page.getByText("Added to RO 4460").first()).toBeVisible()
})

test("customer: the shop asks, the customer approves from the status page", async ({ page }) => {
  await seat(page, SEATS.manager)
  await switchSeat(page, "tech-maria", "/tech")
  await api(page, "POST", "/api/events", {
    type: "RO_LINE_ADDED",
    store_id: "downtown",
    payload: { ro_id: "ro-do-4460", op: "WATER-PUMP", note: "Weeping at the pump", found_by: "t-maria" },
  })
  await switchSeat(page, "sm-downtown", "/app/control-tower")
  await page.locator('[data-tour="inbox"]').getByRole("button", { name: "Send text" }).click()
  await switchSeat(page, "cust-elena", "/status")
  await page.getByRole("group").getByRole("button", { name: "Approve" }).click()
  await expect(page.locator('[data-tour="status-messages"]')).not.toContainText("Choose one", { ignoreCase: true })
})

test("lot walk: one sentence becomes a recon job", async ({ page }) => {
  await seat(page, SEATS.lot)
  await expect(page).toHaveURL(/\/lot/)
  await page.getByLabel("Or type it").fill("U2404 needs wipers and a cabin filter")
  await page.getByRole("button", { name: "Send" }).click()
  await page.getByRole("button", { name: "Log U2404" }).click()
  await expect(page.getByText("Logged U2404").first()).toBeVisible()
  await expect(page.locator('[data-tour="lot-log"]')).toContainText("recon RO I-2001")
})

test("agents: the dispatcher re-plans on its own, says why, and undo works", async ({ page }) => {
  test.setTimeout(180_000) // a deterministic solve: the same plan on a slow CI runner, just later
  await seat(page, SEATS.manager)
  await api(page, "POST", "/api/sim/disruptions", { kind: "no_show" })
  await page.getByRole("button", { name: /^Agents/ }).click()
  const dispatcher = page.locator('[aria-labelledby="agent-dispatcher"]')
  await expect(dispatcher).toContainText("1 done today", { timeout: 120_000 })
  await expect(dispatcher).toContainText("didn't show")
  await dispatcher.getByRole("button", { name: /^Undo/ }).click()
  await expect(page.getByText("Undone").first()).toBeVisible()
})
