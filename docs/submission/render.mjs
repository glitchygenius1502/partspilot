// Render the submission documents to PDF and PNG with the frontend's Playwright.
//   node docs/submission/render.mjs
import path from "node:path"
import { fileURLToPath } from "node:url"
import { chromium } from "../../frontend/node_modules/@playwright/test/index.mjs"

const HERE = path.dirname(fileURLToPath(import.meta.url))
const browser = await chromium.launch()

// The architecture diagram: a 1600 px wide page, as a sharp PNG and a one-page PDF.
{
  const page = await browser.newPage({ viewport: { width: 1600, height: 1000 }, deviceScaleFactor: 2 })
  await page.goto(`file://${path.join(HERE, "architecture.html")}`)
  const height = await page.evaluate(() => Math.ceil(document.documentElement.scrollHeight))
  await page.setViewportSize({ width: 1600, height })
  await page.screenshot({ path: path.join(HERE, "PartsPilot-Architecture.png"), fullPage: true })
  await page.pdf({ path: path.join(HERE, "PartsPilot-Architecture.pdf"), width: "1600px", height: `${height + 2}px`, printBackground: true, pageRanges: "1" })
  console.log(`architecture: 1600 x ${height}`)
  await page.close()
}

// The one-pager: A4 portrait, exactly one page.
{
  const page = await browser.newPage({ viewport: { width: 794, height: 1123 } })
  await page.goto(`file://${path.join(HERE, "one-pager.html")}`)
  const height = await page.evaluate(() => Math.ceil(document.documentElement.scrollHeight))
  if (height > 1123) console.warn(`one-pager is ${height}px tall: more than one A4 page`)
  await page.pdf({ path: path.join(HERE, "PartsPilot-One-Pager.pdf"), format: "A4", printBackground: true, pageRanges: "1" })
  await page.screenshot({ path: "/tmp/pp-ref/one-pager-preview.png", fullPage: true })
  console.log(`one-pager: ${height}px of 1123`)
  await page.close()
}

await browser.close()
