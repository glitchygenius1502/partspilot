import { useEffect, useRef } from "react"

import { cn } from "@/lib/utils"
import { useVoice, voiceAnalysers, type Phase } from "@/lib/voice"
import { levelOf } from "@/lib/voice/player"

/**
 * PartsPilot's voice presence. The AI gradient (agent-only, per the design system) as a small,
 * crisp disc: it swells with your voice while listening, with its own while speaking, and a
 * single arc orbits while it works. Reduced motion: a still disc whose colors carry the state.
 */
export function VoiceOrb({ size = 44, className }: { size?: number; className?: string }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const phase = useRef<Phase>(useVoice.getState().phase)
  const engine = useRef(useVoice.getState().engine)

  useEffect(
    () =>
      useVoice.subscribe((s) => {
        phase.current = s.phase
        engine.current = s.engine
      }),
    []
  )

  useEffect(() => {
    const el = canvas.current
    const g = el?.getContext("2d")
    if (!el || !g) return
    const dpr = Math.min(2, window.devicePixelRatio || 1)
    el.width = size * dpr
    el.height = size * dpr
    g.setTransform(dpr, 0, 0, dpr, 0, 0)
    const css = getComputedStyle(document.documentElement)
    const [a1, a2, a3, a4] = [1, 2, 3, 4].map((i) => css.getPropertyValue(`--ai-${i}`).trim() || "#087aff") as [string, string, string, string]
    const ai = [a1, a2, a3, a4] as const
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches
    const buf = new Float32Array(512)
    const c = size / 2
    const base = size * 0.3
    let level = 0
    let raf = 0
    const t0 = performance.now()

    const draw = (now: number) => {
      const p = phase.current
      const t = (now - t0) / 1000
      const { input, output } = voiceAnalysers()
      let target = 0
      if (p === "listening") target = input ? levelOf(input, buf) : 0.25 + 0.1 * Math.sin(t * 5)
      else if (p === "speaking") target = output && engine.current === "live" ? levelOf(output, buf) : 0.3 + 0.15 * Math.sin(t * 7)
      level += (target - level) * (target > level ? 0.35 : 0.12)
      if (still) level = p === "listening" || p === "speaking" ? 0.2 : 0

      g.clearRect(0, 0, size, size)
      const off = p === "off"
      const breathe = p === "ready" && !still ? Math.sin(t * 1.4) * 0.5 : 0
      const r = base * (1 + level * 0.32) + breathe

      // Halo: one thin gradient ring that opens out with the voice.
      if (!off && level > 0.02) {
        const ring = g.createLinearGradient(0, 0, size, size)
        ring.addColorStop(0, ai[0])
        ring.addColorStop(1, p === "speaking" ? ai[3] : ai[1])
        g.globalAlpha = Math.min(0.55, level * 1.4)
        g.strokeStyle = ring
        g.lineWidth = 1.5
        g.beginPath()
        g.arc(c, c, r + 3 + level * size * 0.12, 0, Math.PI * 2)
        g.stroke()
        g.globalAlpha = 1
      }

      // Body: the gradient turns slowly; its stops say who is talking.
      const a = still ? Math.PI / 4 : t * (p === "thinking" ? 1.6 : 0.35)
      const body = g.createLinearGradient(c - Math.cos(a) * r, c - Math.sin(a) * r, c + Math.cos(a) * r, c + Math.sin(a) * r)
      const stops: readonly string[] = p === "listening" ? [a1, a2] : p === "speaking" ? [a3, a4] : ai
      stops.forEach((col, i) => body.addColorStop(i / (stops.length - 1), col))
      g.globalAlpha = off ? 0.35 : p === "ready" || p === "connecting" ? 0.8 : 1
      g.fillStyle = body
      g.beginPath()
      g.arc(c, c, r, 0, Math.PI * 2)
      g.fill()

      // A soft highlight keeps it reading as an object, not a flat dot.
      const hl = g.createRadialGradient(c - r * 0.35, c - r * 0.4, 0, c - r * 0.35, c - r * 0.4, r * 1.1)
      hl.addColorStop(0, "rgba(255,255,255,0.45)")
      hl.addColorStop(1, "rgba(255,255,255,0)")
      g.fillStyle = hl
      g.beginPath()
      g.arc(c, c, r, 0, Math.PI * 2)
      g.fill()
      g.globalAlpha = 1

      // Working: one arc in orbit (connecting or thinking).
      if ((p === "thinking" || p === "connecting") && !still) {
        const start = t * 4.2
        g.strokeStyle = p === "connecting" ? ai[1] : ai[2]
        g.lineWidth = 2
        g.lineCap = "round"
        g.beginPath()
        g.arc(c, c, base + 5, start, start + Math.PI * 0.55)
        g.stroke()
      }
      raf = requestAnimationFrame(draw)
    }
    raf = requestAnimationFrame(draw)
    return () => cancelAnimationFrame(raf)
  }, [size])

  return <canvas ref={canvas} aria-hidden="true" className={cn("shrink-0", className)} style={{ width: size, height: size }} />
}
