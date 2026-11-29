// Voice end to end in a real browser: a WAV file stands in for the microphone.
// Requires `make dev`. Usage: node scripts/voice-e2e.mjs <file.wav> [hold|handsfree] [outPrefix]
import { mkdir } from "node:fs/promises"
import path from "node:path"
import { chromium } from "@playwright/test"

const BASE = process.env.PP_URL ?? "http://127.0.0.1:5173"
const OUT = path.resolve(import.meta.dirname, "../../.shots")
const [wav, mode = "handsfree", prefix = "voice"] = process.argv.slice(2)
const theme = process.env.PP_THEME ?? "dark"
const t0 = Date.now()
const log = (...a) => console.log(((Date.now() - t0) / 1000).toFixed(1).padStart(6), ...a)

await mkdir(OUT, { recursive: true })
// The full Chromium build has an audio output; the mic is a stream that plays the WAV once (a
// stand-in for getUserMedia, which fake capture devices don't reliably provide in CI sandboxes).
const browser = await chromium.launch({ channel: "chromium", args: ["--autoplay-policy=no-user-gesture-required"] })
const width = Number(process.env.PP_WIDTH ?? 1440)
const context = await browser.newContext({ viewport: { width, height: width < 600 ? 844 : 900 }, deviceScaleFactor: 2 })
await context.route("**/__fake-mic.wav", (route) => route.fulfill({ path: path.resolve(wav), contentType: "audio/wav" }))
await context.addInitScript(() => {
  navigator.mediaDevices.getUserMedia = async () => {
    const ctx = new AudioContext()
    const data = await (await fetch("/__fake-mic.wav")).arrayBuffer()
    const buffer = await ctx.decodeAudioData(data)
    const src = ctx.createBufferSource()
    src.buffer = buffer
    const dest = ctx.createMediaStreamDestination()
    src.connect(dest)
    src.start()
    return dest.stream
  }
})
await context.addInitScript((pref) => localStorage.setItem("pp-theme", JSON.stringify({ state: { pref }, version: 0 })), theme)
const page = await context.newPage()
page.on("console", (m) => m.type() === "error" && log("console.error", m.text()))
page.on("pageerror", (e) => log("pageerror", e.message))
await page.goto(`${BASE}/start`)
await page.getByRole("list", { name: "Personas" }).getByRole("button").first().click()
await page.waitForURL("**/app/control-tower")
await page.getByRole("grid", { name: "Bay timeline" }).getByRole("row").nth(3).waitFor()
await page.getByRole("button", { name: "Demo moments" }).click()
await page.getByRole("menuitem", { name: /Online booking/ }).click()
await page.waitForTimeout(500)
await page.getByRole("button", { name: "Ask PartsPilot" }).click()
const mic = page.getByRole("button", { name: /Hold to talk|Hands-free is on/ })
await mic.waitFor()
const box = await mic.boundingBox()
await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2)
await page.mouse.down()
if (mode === "hold") await page.waitForTimeout(4200)
await page.mouse.up()
log("mic", mode)
const shots = [
  ["armed", page.getByText("Say “confirm” or “cancel”"), 40000],
  ["confirmed", page.getByText("Confirmed by voice"), 40000],
]
for (const [name, loc, timeout] of shots) {
  try {
    await loc.first().waitFor({ timeout })
    log("saw", name)
    await page.waitForTimeout(name === "armed" ? 2500 : 1200)
    const file = path.join(OUT, `${prefix}-${name}-${theme}-${width}.png`)
    await page.screenshot({ path: file })
    log("shot", path.relative(process.cwd(), file))
  } catch {
    log("missed", name)
    await page.screenshot({ path: path.join(OUT, `${prefix}-missed-${name}-${theme}-${width}.png`) })
    break
  }
}
const turns = await page.locator("aside[aria-label='Ask PartsPilot'] ol > li").allInnerTexts()
log("turns", JSON.stringify(turns.map((t) => t.replace(/\s+/g, " ").slice(0, 160)), null, 1))
await browser.close()
