// Visual QA: screenshot key screens in light/dark at 3 widths into ../.shots/
// Requires `make dev` running. Usage: node scripts/screenshots.mjs [filter]
import { mkdir } from "node:fs/promises"
import path from "node:path"
import { chromium } from "@playwright/test"

const BASE = process.env.PP_URL ?? "http://127.0.0.1:5173"
const OUT = path.resolve(import.meta.dirname, "../../.shots")
const WIDTHS = (process.env.PP_WIDTHS ?? "1440,1024,390").split(",").map(Number)
const THEMES = (process.env.PP_THEMES ?? "dark,light").split(",")
const filter = process.argv[2] ?? ""

const SCREENS = [
  { name: "start", run: async (page) => { await page.goto(`${BASE}/start`); await page.getByRole("list", { name: "Personas" }).getByRole("button").nth(4).waitFor(); await page.waitForTimeout(700) } },
  { name: "control-tower", run: async (page) => {
      await page.goto(`${BASE}/start`)
      await page.getByRole("list", { name: "Personas" }).getByRole("button").first().click()
      await page.waitForURL("**/app/control-tower")
      await page.getByRole("grid", { name: "Bay timeline" }).getByRole("row").nth(3).waitFor()
      await page.waitForTimeout(400)
    } },
  { name: "ct-booking", run: async (page) => {
      await page.goto(`${BASE}/start`)
      await page.getByRole("list", { name: "Personas" }).getByRole("button").first().click()
      await page.waitForURL("**/app/control-tower")
      await page.getByRole("button", { name: "Demo moments" }).click()
      await page.getByRole("menuitem", { name: /Online booking/ }).click()
      await page.getByText("Front brake pad set short").first().waitFor()
      await page.getByText("Front brake pad set short").first().click()
      await page.getByText("Work and parts").waitFor()
      await page.mouse.move(0, 0)
      await page.waitForTimeout(600)
    } },
  { name: "ct-stall", run: async (page) => {
      await page.goto(`${BASE}/start`)
      await page.getByRole("list", { name: "Personas" }).getByRole("button").first().click()
      await page.waitForURL("**/app/control-tower")
      for (const label of [/Online booking/, /water pump/]) {
        await page.getByRole("button", { name: "Demo moments" }).click()
        await page.getByRole("menuitem", { name: label }).click()
        await page.waitForTimeout(400)
      }
      await page.getByText(/Stalled · waiting on water pump/).first().click()
      await page.getByText("Work and parts").waitFor()
      await page.mouse.move(0, 0)
      await page.waitForTimeout(600)
    } },
  { name: "ct-sourcing", run: async (page) => {
      await page.goto(`${BASE}/start`)
      await page.getByRole("list", { name: "Personas" }).getByRole("button").first().click()
      await page.waitForURL("**/app/control-tower")
      await page.getByRole("button", { name: "Demo moments" }).click()
      await page.getByRole("menuitem", { name: /Online booking/ }).click()
      await page.getByText("Front brake pad set short").first().click()
      await page.getByRole("button", { name: /Request from Northgate/ }).first().click()
      await page.getByText("Awaiting approval").first().waitFor()
      await page.mouse.move(0, 0)
      await page.waitForTimeout(800)
    } },
  { name: "parts-desk", run: async (page) => {
      await page.goto(`${BASE}/start`)
      await page.getByRole("list", { name: "Personas" }).getByRole("button").first().click()
      await page.waitForURL("**/app/control-tower")
      await page.getByRole("button", { name: "Demo moments" }).click()
      await page.getByRole("menuitem", { name: /Online booking/ }).click()
      await page.getByText("Front brake pad set short").first().click()
      await page.getByRole("button", { name: /Request from Northgate/ }).first().click()
      await page.getByText("Awaiting approval").first().waitFor()
      await page.getByRole("button", { name: /Signed in as/ }).click()
      await page.getByRole("menuitem", { name: /Nora Chen/ }).click()
      await page.waitForURL("**/app/parts-desk")
      await page.getByRole("button", { name: /Approve and send/ }).waitFor()
      await page.mouse.move(0, 0)
      await page.waitForTimeout(800)
    } },
  { name: "lab", full: true, widths: [1440], run: async (page) => { await page.goto(`${BASE}/lab`); await page.waitForTimeout(400) } },
]

await mkdir(OUT, { recursive: true })
const browser = await chromium.launch()
for (const theme of THEMES) {
  for (const screen of SCREENS.filter((s) => s.name.includes(filter))) {
    for (const width of screen.widths ?? WIDTHS) {
      const context = await browser.newContext({ viewport: { width, height: width < 600 ? 844 : 900 }, deviceScaleFactor: 2 })
      await context.addInitScript((pref) => localStorage.setItem("pp-theme", JSON.stringify({ state: { pref }, version: 0 })), theme)
      const page = await context.newPage()
      await screen.run(page)
      const file = path.join(OUT, `${screen.name}-${theme}-${width}.png`)
      await page.screenshot({ path: file, fullPage: !!screen.full })
      console.log("shot", path.relative(process.cwd(), file))
      await context.close()
    }
  }
}
await browser.close()
