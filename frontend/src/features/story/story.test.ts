import { describe, expect, it } from "vitest"

import manifest from "../../../public/story/manifest.json"
import { CHAPTERS, STEPS } from "./script"

type Clip = { caption: string; match: number; file: string }
const clips = manifest as Record<string, Clip>
// Which clip files exist (Vite resolves the glob at build time).
const files = new Set(Object.keys(import.meta.glob("../../../public/story/*.m4a")).map((p) => p.split("/").pop()))

async function digest(text: string): Promise<string> {
  const hash = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text))
  return Array.from(new Uint8Array(hash), (b) => b.toString(16).padStart(2, "0")).join("").slice(0, 12)
}

describe("story script", () => {
  it("has unique clip ids and walks the chapters in order", () => {
    expect(new Set(STEPS.map((s) => s.id)).size).toBe(STEPS.length)
    const chapters = STEPS.map((s) => s.chapter)
    expect(chapters).toEqual([...chapters].sort((a, b) => a - b))
    expect(new Set(chapters).size).toBe(CHAPTERS.length)
  })

  it("has a recorded, verified narration clip for every caption as written", async () => {
    for (const step of STEPS) {
      const clip = clips[step.id]
      expect(clip, `${step.id}: run "uv run python scripts/story_voice.py" in backend`).toBeDefined()
      expect(clip!.caption, `${step.id}: the caption changed since it was recorded`).toBe(await digest(step.caption))
      expect(clip!.match).toBeGreaterThanOrEqual(0.97)
      expect(files.has(clip!.file), `${clip!.file} is missing`).toBe(true)
    }
  })
})
