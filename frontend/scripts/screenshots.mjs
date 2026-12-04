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

async function signIn(page) {
  await page.goto(`${BASE}/start`)
  await page.getByRole("list", { name: "Personas" }).getByRole("button").first().click()
  await page.waitForURL("**/app/control-tower")
  await page.getByRole("grid", { name: "Bay timeline" }).getByRole("row").nth(3).waitFor()
}

async function moment(page, label) {
  await page.getByRole("button", { name: "Demo moments" }).click()
  await page.getByRole("menuitem", { name: label }).click()
  await page.waitForTimeout(450)
}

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
  { name: "ct-plan", run: async (page) => {
      await page.goto(`${BASE}/start`)
      await page.getByRole("list", { name: "Personas" }).getByRole("button").first().click()
      await page.waitForURL("**/app/control-tower")
      await page.getByRole("button", { name: "Demo moments" }).click()
      await page.getByRole("menuitem", { name: /Online booking/ }).click()
      await page.waitForTimeout(500)
      await page.getByRole("button", { name: /Re-plan day/ }).click()
      await page.getByText("Proposed plan").waitFor({ timeout: 20000 })
      await page.mouse.move(0, 0)
      await page.waitForTimeout(900)
    } },
  { name: "ct-applied", run: async (page) => {
      await page.goto(`${BASE}/start`)
      await page.getByRole("list", { name: "Personas" }).getByRole("button").first().click()
      await page.waitForURL("**/app/control-tower")
      await page.getByRole("button", { name: "Demo moments" }).click()
      await page.getByRole("menuitem", { name: /Online booking/ }).click()
      await page.waitForTimeout(500)
      await page.getByRole("button", { name: /Re-plan day/ }).click()
      await page.getByRole("button", { name: /Approve plan/ }).click({ timeout: 20000 })
      await page.getByText("Plan applied").waitFor()
      await page.mouse.move(0, 0)
      await page.waitForTimeout(1200)
    } },
  { name: "ct-planning", run: async (page) => {
      await page.goto(`${BASE}/start`)
      await page.getByRole("list", { name: "Personas" }).getByRole("button").first().click()
      await page.waitForURL("**/app/control-tower")
      await page.getByRole("button", { name: /Re-plan day/ }).click()
      await page.getByText("Re-planning the day").waitFor()
      await page.waitForTimeout(1300)
    } },
  { name: "ct-drag", run: async (page) => {
      await page.goto(`${BASE}/start`)
      await page.getByRole("list", { name: "Personas" }).getByRole("button").first().click()
      await page.waitForURL("**/app/control-tower")
      await page.getByRole("radio", { name: "Day" }).click()
      await page.waitForTimeout(400)
      const block = page.getByRole("gridcell", { name: /^RO 4471,/ })
      const box = await block.boundingBox()
      const row = await page.getByRole("rowheader").filter({ hasText: "Bay 3" }).boundingBox()
      const nine = await page.getByRole("columnheader", { name: "Time of day" }).getByText("9a", { exact: true }).boundingBox()
      const ten = await page.getByRole("columnheader", { name: "Time of day" }).getByText("10a", { exact: true }).boundingBox()
      const targetX = (nine.x + ten.x) / 2 + nine.width / 2 + 4
      await page.mouse.move(box.x + 6, box.y + box.height / 2)
      await page.mouse.down()
      await page.mouse.move(box.x + 30, box.y + box.height / 2, { steps: 4 })
      await page.mouse.move(targetX, row.y + row.height / 2, { steps: 12 })
      await page.waitForTimeout(300)
      await page.screenshot({ path: path.join(OUT, "ct-drag-target-dark-1440.png") })
      await page.mouse.up()
      await page.waitForTimeout(1500)
      await page.screenshot({ path: path.join(OUT, "ct-drag-after-dark-1440.png") })
      await page.getByText("Proposed plan").waitFor({ timeout: 20000 })
      await page.mouse.move(0, 0)
      await page.waitForTimeout(900)
    } },
  { name: "gov-inbox", run: async (page) => {
      await signIn(page)
      await moment(page, /Online booking/)
      await page.getByRole("tab", { name: /Inbox/ }).click()
      await page.getByRole("button", { name: "Approve request" }).first().waitFor()
      await page.mouse.move(0, 0)
      await page.waitForTimeout(700)
    } },
  { name: "gov-text", run: async (page) => {
      await signIn(page)
      await moment(page, /Online booking/)
      await moment(page, /water pump/)
      await page.getByText(/Stalled · waiting on water pump/).first().click()
      await page.getByRole("button", { name: "Send text" }).waitFor()
      await page.mouse.move(0, 0)
      await page.waitForTimeout(700)
    } },
  { name: "gov-thread", run: async (page) => {
      await signIn(page)
      await moment(page, /water pump/)
      await page.getByText(/Stalled · waiting on water pump/).first().click()
      await page.getByRole("button", { name: "Send text" }).click()
      await page.getByText(/Waiting for Elena's reply/).waitFor()
      await page.waitForTimeout(400)
      await page.getByRole("button", { name: /1\s*Approve/ }).click()
      await page.getByText("Customer approved", { exact: true }).waitFor()
      await page.getByText("Customer texts").scrollIntoViewIfNeeded()
      await page.mouse.move(0, 0)
      await page.waitForTimeout(700)
    } },
  { name: "gov-notify", run: async (page) => {
      await signIn(page)
      await moment(page, /Online booking/)
      await moment(page, /water pump/)
      await page.getByRole("button", { name: /Notifications/ }).click()
      await page.getByText("Mark all read").waitFor()
      await page.waitForTimeout(500)
    } },
  { name: "policies", run: async (page) => {
      await signIn(page)
      await page.goto(`${BASE}/app/policies`)
      await page.getByRole("radio", { name: /Assist/ }).waitFor()
      await page.getByRole("radio", { name: /Auto/ }).click()
      await page.getByText("Unsaved changes").waitFor()
      await page.waitForTimeout(700)
    } },
  { name: "audit", run: async (page) => {
      await signIn(page)
      await moment(page, /Online booking/)
      await page.getByRole("tab", { name: /Inbox/ }).click()
      await page.getByRole("button", { name: "Approve request" }).first().click()
      await page.waitForTimeout(500)
      await page.getByRole("link", { name: "Audit" }).click()
      await page.getByText("Chain intact").waitFor()
      await page.waitForTimeout(500)
    } },
  { name: "audit-tamper", run: async (page) => {
      await signIn(page)
      await moment(page, /Online booking/)
      await page.getByRole("link", { name: "Audit" }).click()
      await page.getByText("Chain intact").waitFor()
      await page.getByRole("button", { name: "Tamper test" }).click()
      await page.getByText(/Chain broken at entry/).waitFor()
      await page.waitForTimeout(900)
    } },
  { name: "sim-clock", run: async (page) => {
      await signIn(page)
      await page.getByRole("button", { name: /Shop time .* Clock settings/ }).click()
      await page.getByText("Random disruptions").waitFor()
      await page.waitForTimeout(400)
    } },
  { name: "sim-menu", run: async (page) => {
      await signIn(page)
      await page.getByRole("button", { name: "Demo moments" }).click()
      await page.getByText("Throw a curveball, now").waitFor()
      await page.getByText("Vendor delivery slips").waitFor()
      await page.waitForTimeout(400)
    } },
  { name: "sim-running", run: async (page) => {
      await signIn(page)
      await page.getByRole("button", { name: /Shop time .* Clock settings/ }).click()
      await page.getByRole("button", { name: "11 AM" }).click()
      await page.keyboard.press("Escape")
      await page.waitForTimeout(1200)
      await page.mouse.move(0, 0)
    } },
  { name: "impact", run: async (page) => {
      await page.setViewportSize({ width: page.viewportSize().width, height: 2300 })
      await signIn(page)
      await moment(page, /Online booking/)
      await page.getByRole("link", { name: "Impact" }).click()
      await page.getByText("Through the day").waitFor({ timeout: 90000 })
      await page.getByText("Average day, with the middle 80% of days").waitFor()
      await page.waitForTimeout(800)
    } },
  { name: "agent-brief", run: async (page) => {
      await signIn(page)
      await moment(page, /Online booking/)
      await page.getByRole("button", { name: "Ask PartsPilot" }).click()
      await page.getByText("Good morning, Downtown").waitFor()
      await page.waitForTimeout(600)
    } },
  { name: "agent-answer", run: async (page) => {
      await signIn(page)
      await moment(page, /Online booking/)
      await page.getByRole("button", { name: "Ask PartsPilot" }).click()
      await page.getByRole("textbox", { name: "Ask PartsPilot" }).fill("Why is RO 4485 at risk, and where can we get the pads?")
      await page.keyboard.press("Enter")
      await page.getByRole("button", { name: "Show trace" }).waitFor({ timeout: 60000 })
      await page.getByRole("button", { name: "Show trace" }).click()
      await page.waitForTimeout(600)
    } },
  { name: "agent-order", run: async (page) => {
      await signIn(page)
      await moment(page, /Online booking/)
      await page.getByRole("button", { name: "Ask PartsPilot" }).click()
      await page.getByRole("textbox", { name: "Ask PartsPilot" }).fill("Text the customer of RO 4485 that it will be late")
      await page.keyboard.press("Enter")
      await page.getByRole("button", { name: "Show trace" }).waitFor({ timeout: 60000 })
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
      // The first-visit tour invitation would sit over the screens being shot.
      await context.addInitScript(() => localStorage.setItem("pp-tour", JSON.stringify({ state: { offered: true, done: {} }, version: 0 })))
      const page = await context.newPage()
      try {
        await screen.run(page)
        const file = path.join(OUT, `${screen.name}-${theme}-${width}.png`)
        await page.screenshot({ path: file, fullPage: !!screen.full })
        console.log("shot", path.relative(process.cwd(), file))
      } catch (e) {
        console.log("skipped", screen.name, theme, width, "-", String(e.message ?? e).split("\n")[0]) // one bad screen doesn't stop the set
      } finally {
        await context.close()
      }
    }
  }
}
await browser.close()
