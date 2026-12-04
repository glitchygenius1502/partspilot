import AxeBuilder from "@axe-core/playwright"
import { expect, test, type Page } from "@playwright/test"

import { SEATS, prepare, seat } from "./helpers"

type Screen = { path: string; ready: (p: Page) => Promise<unknown> }
const visible = (name: string) => (p: Page) => p.getByRole("heading", { name }).first().waitFor()
const OFFICE: Screen[] = [
  { path: "/app/control-tower", ready: (p) => p.getByRole("grid", { name: "Bay timeline" }).waitFor() },
  { path: "/app/lot", ready: visible("Lot") },
  { path: "/app/network", ready: visible("Network") },
  { path: "/app/impact", ready: visible("Impact") },
  { path: "/app/insights", ready: visible("Insights") },
  { path: "/app/policies", ready: visible("Dispatcher agent") },
  { path: "/app/audit", ready: visible("Audit") },
]
const GROUPS: { seat: string | null; screens: Screen[] }[] = [
  {
    seat: null,
    screens: [
      {
        path: "/",
        // The hero's Without / With toggle flips on a timer; hovering holds it, so axe measures it at rest.
        ready: async (p) => {
          await visible("Keep every bay earning.")(p)
          await p.getByRole("radiogroup", { name: "Compare" }).hover()
        },
      },
      { path: "/start", ready: visible("Choose a seat") },
    ],
  },
  { seat: SEATS.manager, screens: OFFICE },
  { seat: SEATS.parts, screens: [{ path: "/app/parts-desk", ready: visible("Parts Desk") }] },
  { seat: SEATS.tech, screens: [{ path: "/tech", ready: (p) => p.locator('[data-tour="tech-job"]').waitFor() }] },
  { seat: SEATS.lot, screens: [{ path: "/lot", ready: (p) => p.locator('[data-tour="lot-map"]').waitFor() }] },
  { seat: SEATS.customer, screens: [{ path: "/status", ready: (p) => p.locator('[data-tour="status-card"]').waitFor() }] },
]

/** Wait until no one-off animation (an entrance, a fade) is still running: axe should see the
 *  screen as people do once it has settled. Looping ambience (the aurora, a pulse) is ignored. */
async function settled(page: Page) {
  await page
    .waitForFunction(
      () =>
        document.getAnimations().every((a) => {
          const timing = a.effect?.getComputedTiming()
          return a.playState !== "running" || timing?.iterations === Infinity
        }),
      undefined,
      { timeout: 4000 }
    )
    .catch(() => undefined) // a page that never settles is still scanned
}

async function serious(page: Page) {
  await settled(page)
  const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze()
  return result.violations
    .filter((v) => v.impact === "serious" || v.impact === "critical")
    .map((v) => `${v.id} (${v.impact}): ${v.help}\n    ${v.nodes.slice(0, 4).map((n) => n.target.join(" ")).join("\n    ")}`)
}

for (const theme of ["dark", "light"] as const) {
  for (const group of GROUPS) {
    test(`accessibility, ${theme}: ${group.seat ?? "public"} screens have no serious issues`, async ({ page }) => {
      if (group.seat) await seat(page, group.seat, theme)
      else await prepare(page, theme)
      const found: string[] = []
      for (const screen of group.screens) {
        await page.goto(screen.path)
        await screen.ready(page)
        await page.waitForTimeout(600) // let entrance animations settle
        found.push(...(await serious(page)).map((v) => `${screen.path}: ${v}`))
      }
      expect(found, found.join("\n")).toEqual([])
    })
  }
}

const SIZES = [
  { name: "desktop", width: 1440, height: 900 },
  { name: "tablet", width: 1024, height: 768 },
  { name: "phone", width: 390, height: 844 },
]

for (const size of SIZES) {
  test(`responsive, ${size.name}: no page scrolls sideways`, async ({ page }) => {
    await page.setViewportSize({ width: size.width, height: size.height })
    const check = async (path: string, ready: (p: Page) => Promise<unknown>) => {
      await page.goto(path)
      await ready(page)
      await page.waitForTimeout(400)
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
      expect(overflow, `${path} at ${size.width}px is ${overflow}px too wide`).toBeLessThanOrEqual(1)
    }
    await prepare(page)
    await check("/", visible("Keep every bay earning."))
    await check("/start", visible("Choose a seat"))
    if (size.name === "phone") {
      // The office runs on desktops and tablets; phones get the technician, lot and customer apps.
      for (const [name, path, marker] of [
        [SEATS.tech, "/tech", "tech-job"],
        [SEATS.lot, "/lot", "lot-map"],
        [SEATS.customer, "/status", "status-card"],
      ] as const) {
        await seat(page, name)
        await check(path, (p) => p.locator(`[data-tour="${marker}"]`).waitFor())
      }
      return
    }
    await seat(page, SEATS.manager)
    for (const screen of OFFICE) await check(screen.path, screen.ready)
  })
}
