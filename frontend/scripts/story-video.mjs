// Record story mode as a narrated MP4: docs/media/partspilot-story.mp4
//
//   npm run story:video        (dev servers running: make dev)
//
// Playwright records the screen; the story logs when each narration clip starts playing, and the
// clips are laid onto one voice track at exactly those moments with the bundled ffmpeg
// (imageio-ffmpeg, a backend dev dependency), then muxed with the video.
import { execFileSync } from "node:child_process"
import fs from "node:fs"
import os from "node:os"
import path from "node:path"
import { fileURLToPath } from "node:url"

import { chromium } from "@playwright/test"

const HERE = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(HERE, "../..")
const BASE = process.env.PP_BASE ?? "http://127.0.0.1:5173"
const OUT = path.join(ROOT, "docs/media/partspilot-story.mp4")
const SIZE = { width: 1440, height: 900 }
const theme = process.argv.includes("--light") ? "light" : "dark"

const ffmpeg = execFileSync("uv", ["run", "python", "-c", "import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())"], {
  cwd: path.join(ROOT, "backend"),
  encoding: "utf8",
}).trim()

const work = fs.mkdtempSync(path.join(os.tmpdir(), "pp-story-"))
const browser = await chromium.launch({ channel: "chromium", args: ["--autoplay-policy=no-user-gesture-required"] })
const context = await browser.newContext({ viewport: SIZE, deviceScaleFactor: 1, recordVideo: { dir: work, size: SIZE } })
await context.addInitScript((t) => {
  localStorage.setItem("pp-theme", JSON.stringify({ state: { pref: t }, version: 0 }))
}, theme)
const page = await context.newPage()
const videoStart = Date.now() // recording begins with the page
page.on("pageerror", (e) => console.error("page error:", e.message))

await page.goto(`${BASE}/start`)
await page.waitForTimeout(1500)
await page.getByRole("button", { name: /Watch the story/ }).click()
const bar = page.getByRole("region", { name: "Story mode" })
await bar.waitFor()
const started = Date.now()
for (;;) {
  const caption = (await bar.locator("p").textContent().catch(() => "")) ?? ""
  if (caption.startsWith("That's the story")) break
  if (caption.startsWith("Story:")) throw new Error(caption)
  if (Date.now() - started > 9 * 60_000) throw new Error("the story took too long")
  await page.waitForTimeout(500)
}
await page.waitForTimeout(3000)
const marks = await page.evaluate(() => window.__storyTimeline ?? [])
const video = page.video()
await context.close()
await browser.close()
const webm = await video.path()
console.log(`recorded ${((Date.now() - videoStart) / 1000).toFixed(0)}s of video, ${marks.length} narration clips`)

// One voice track: each clip delayed to the moment it played on screen.
const clips = marks.map((m) => ({ file: path.join(ROOT, "frontend/public/story", `${m.id}.m4a`), delay: Math.max(0, m.at - videoStart) }))
const inputs = ["-y", "-i", webm, ...clips.flatMap((c) => ["-i", c.file])]
const delays = clips.map((c, i) => `[${i + 1}:a]adelay=${c.delay}|${c.delay}[a${i}]`)
const mix = `${clips.map((_, i) => `[a${i}]`).join("")}amix=inputs=${clips.length}:normalize=0:dropout_transition=0[voice]`
fs.mkdirSync(path.dirname(OUT), { recursive: true })
execFileSync(
  ffmpeg,
  [
    ...inputs,
    "-filter_complex",
    [...delays, mix].join(";"),
    "-map",
    "0:v",
    "-map",
    "[voice]",
    "-c:v",
    "libx264",
    "-preset",
    "slow",
    "-crf",
    "26",
    "-pix_fmt",
    "yuv420p",
    "-c:a",
    "aac",
    "-b:a",
    "128k",
    "-movflags",
    "+faststart",
    "-shortest",
    OUT,
  ],
  { stdio: ["ignore", "ignore", "inherit"] }
)
const mb = (fs.statSync(OUT).size / 1e6).toFixed(1)
console.log(`wrote ${path.relative(ROOT, OUT)} (${mb} MB)`)
fs.rmSync(work, { recursive: true, force: true })
