import { FastForwardIcon, PauseIcon, PlayIcon, SkipForwardIcon, SpeakerHighIcon, SpeakerSlashIcon, XIcon } from "@phosphor-icons/react"
import { useQueryClient } from "@tanstack/react-query"
import { useCallback, useEffect, useRef } from "react"
import { useNavigate } from "react-router"

import { AiMark } from "@/components/brand/AiMark"
import { homeFor } from "@/app/nav"
import { Spotlight } from "@/features/tour/Spotlight"
import { ask, useAgent } from "@/lib/agent"
import { useAgentsPanel } from "@/lib/agents"
import { api } from "@/lib/api/client"
import type { Action, SessionOut } from "@/lib/api/types"
import { useHelp } from "@/lib/help"
import { disconnectLive } from "@/lib/live"
import { requestStory, storyRequests, useStory } from "@/lib/story"
import { useSession } from "@/lib/session"
import { useTourMuted } from "@/lib/tour"
import { useUi } from "@/lib/ui"
import { cn, isTypingTarget } from "@/lib/utils"

import { CHAPTERS, STEPS, type StoryCtx } from "./script"

const POLL = 120
const sleep = (ms: number) => new Promise<void>((r) => window.setTimeout(r, ms))

async function poll<T>(find: () => T | null | undefined, ms: number, what: string): Promise<T> {
  const until = Date.now() + ms
  for (;;) {
    const v = find()
    if (v) return v
    if (Date.now() > until) throw new Error(`Story: timed out waiting for ${what}`)
    await sleep(POLL)
  }
}

function buttonIn(scope: string, text: string): HTMLButtonElement | null {
  const root = document.querySelector(scope)
  if (!root) return null
  const all = Array.from(root.querySelectorAll<HTMLButtonElement>("button"))
  return all.find((b) => !b.disabled && (b.textContent ?? "").includes(text)) ?? null
}

type Mark = { id: string; at: number }
const timeline = () => (window as unknown as { __storyTimeline?: Mark[] }).__storyTimeline

/** Estimated reading time when there's no recorded narration (or it's muted). */
const readingMs = (text: string) => Math.max(3200, text.split(/\s+/).length * 330)

/** Play one caption's narration and resolve when it's done (or skipped). */
function narrate(id: string, text: string, muted: boolean, signal: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    let settled = false
    let unsubscribe = () => {}
    const done = () => {
      if (settled) return
      settled = true
      unsubscribe()
      audio.pause()
      window.speechSynthesis?.cancel()
      resolve()
    }
    const audio = new Audio(`/story/${id}.m4a`)
    signal.addEventListener("abort", done)
    audio.onplaying = () => timeline()?.push({ id, at: Date.now() }) // the video recorder lays the voice track from this
    const fallback = () => {
      if (settled) return
      if (!muted && "speechSynthesis" in window) {
        const u = new SpeechSynthesisUtterance(text)
        u.lang = "en-US"
        u.rate = 1.02
        u.onend = done
        u.onerror = () => window.setTimeout(done, readingMs(text))
        window.setTimeout(done, readingMs(text) * 1.8 + 2000) // some browsers never say they finished
        window.speechSynthesis.speak(u)
      } else window.setTimeout(done, readingMs(text))
    }
    if (muted) {
      window.setTimeout(done, readingMs(text))
      return
    }
    audio.onended = () => window.setTimeout(done, 350)
    audio.onerror = fallback
    audio.play().catch(fallback)
    unsubscribe = useStory.subscribe((s, prev) => {
      if (s.paused && !prev.paused) audio.pause()
      if (!s.paused && prev.paused && !settled) void audio.play().catch(() => undefined)
    })
  })
}

/** Mounted once above every screen: runs the story and draws its director bar. */
export function StoryHost() {
  const navigate = useNavigate()
  const qc = useQueryClient()
  const story = useStory()
  const run = useRef<{ cancelled: boolean; skipTo: number | null; step: AbortController | null } | null>(null)
  const register = useHelp((s) => s.register)

  const ctx = useCallback(
    (): StoryCtx => ({
      seat: async (personaId) => {
        const out = await api.post<SessionOut>("/api/sessions/persona", { persona_id: personaId })
        // A title card on its own (data-free) route: the old seat's screen is gone before the token
        // changes, and the new seat's screen only mounts once it has.
        const p = out.persona
        useStory.getState().set({ seatCard: { name: p.name, title: p.title, description: p.description } })
        navigate("/switching")
        await sleep(250)
        useSession.getState().set(out)
        useUi.setState({ viewStoreId: null })
        useAgent.getState().reset()
        await qc.invalidateQueries()
        await sleep(900)
        navigate(homeFor(p.role))
        useStory.getState().set({ seatCard: null })
        await sleep(700)
      },
      nav: async (path) => {
        navigate(path)
        await sleep(500)
      },
      waitFor: (selector, ms = 12_000) => poll(() => document.querySelector(selector), ms, selector),
      waitText: (scope, text, ms = 15_000) =>
        poll(() => {
          const el = document.querySelector<HTMLElement>(scope)
          return el && (el.textContent ?? "").includes(text) ? el : null
        }, ms, `“${text}” in ${scope}`),
      clickText: async (scope, text, ms = 15_000) => {
        const b = await poll(() => buttonIn(scope, text), ms, `a “${text}” button in ${scope}`)
        b.click()
        await sleep(450)
      },
      clickFirst: async (scope) => {
        const b = await poll(() => buttonIn(scope, ""), 12_000, `a button in ${scope}`)
        b.click()
        await sleep(450)
      },
      fill: async (selector, value) => {
        const el = (await poll(() => document.querySelector(selector), 12_000, selector)) as HTMLInputElement | HTMLTextAreaElement
        const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype
        Object.getOwnPropertyDescriptor(proto, "value")?.set?.call(el, value)
        el.dispatchEvent(new Event("input", { bubbles: true }))
        await sleep(300)
      },
      post: (path, body) => api.post(path, (body ?? {}) as Record<string, unknown>),
      until: async (check, ms = 15_000) => {
        const end = Date.now() + ms
        while (!(await check())) {
          if (Date.now() > end) throw new Error("Story: the shop didn't get there in time")
          await sleep(400)
        }
      },
      actions: () => api.get<Action[]>("/api/stores/downtown/actions?limit=200"),
      ask: async (text, view) => {
        await ask(text, view, () => {}, "text", true)
      },
      openAgents: (open) => useAgentsPanel.getState().setOpen(open),
      sleep,
    }),
    [navigate, qc]
  )

  const stop = useCallback(() => {
    if (run.current) run.current.cancelled = true
    run.current?.step?.abort()
    window.speechSynthesis?.cancel()
    useStory.getState().set({ playing: false, paused: false, caption: "", target: undefined, busy: false })
    useTourMuted.getState().set(false)
  }, [])

  const start = useCallback(async () => {
    stop()
    const me = { cancelled: false, skipTo: null as number | null, step: null as AbortController | null }
    run.current = me
    const set = useStory.getState().set
    set({ playing: true, paused: false, step: 0, caption: "Setting up a fresh demo day…", target: undefined, busy: true, error: null })
    ;(window as unknown as { __storyTimeline?: Mark[] }).__storyTimeline = []
    useTourMuted.getState().set(true)
    useAgent.getState().setOpen(false)
    useAgentsPanel.getState().setOpen(false)
    try {
      // Every screen the story visits, loaded up front: seat switches are instant.
      await Promise.all([
        import("@/features/control-tower/ControlTowerPage"),
        import("@/features/parts-desk/PartsDeskPage"),
        import("@/features/tech/TechPage"),
        import("@/features/status/StatusPage"),
        import("@/features/lot/LotPage"),
        import("@/features/impact/ImpactPage"),
      ])
      // A fresh day, so the story plays the same way every time.
      disconnectLive()
      const out = await api.postAnon<SessionOut>("/api/sessions", { persona_id: "sm-downtown" })
      useSession.getState().set(out)
      useUi.setState({ viewStoreId: null })
      useAgent.getState().reset()
      qc.clear()
      navigate("/app/control-tower")
      await sleep(1200)
      const c = ctx()
      for (let i = 0; i < STEPS.length; i++) {
        if (me.cancelled) return
        const step = STEPS[i]!
        const fast = me.skipTo != null && i < me.skipTo
        if (me.skipTo != null && i >= me.skipTo) me.skipTo = null
        set({ busy: true, target: undefined }) // the last caption stays up while the next moment is set up
        await step.before?.(c)
        if (me.cancelled) return
        if (!fast) {
          set({ step: i, caption: step.caption, target: step.target, busy: false })
          me.step = new AbortController()
          await narrate(step.id, step.caption, useStory.getState().muted, me.step.signal)
          while (useStory.getState().paused && !me.cancelled) await sleep(150)
        }
        if (fast) set({ step: i })
        await step.after?.(c)
      }
      set({ busy: false, caption: "That's the story. Everything you saw is live: pick any seat and explore.", target: undefined })
      await sleep(4000)
      if (!me.cancelled) stop()
    } catch (e) {
      set({ error: e instanceof Error ? e.message : String(e), busy: false })
    }
  }, [ctx, navigate, qc, stop])

  useEffect(() => {
    const onStart = () => void start()
    storyRequests.addEventListener("start", onStart)
    return () => storyRequests.removeEventListener("start", onStart)
  }, [start])
  useEffect(() => {
    register("story", requestStory)
    return () => register("story", null)
  }, [register])

  const next = useCallback(() => run.current?.step?.abort(), [])
  const skipChapter = useCallback(() => {
    const r = run.current
    if (!r) return
    const ch = STEPS[useStory.getState().step]?.chapter ?? 0
    const first = STEPS.findIndex((s) => s.chapter > ch)
    r.skipTo = first < 0 ? STEPS.length : first
    r.step?.abort()
  }, [])

  useEffect(() => {
    if (!story.playing) return
    const onKey = (e: KeyboardEvent) => {
      if (isTypingTarget(e)) return
      if (e.key === " ") useStory.getState().set({ paused: !useStory.getState().paused })
      else if (e.key === "ArrowRight") next()
      else if (e.key === "Escape") stop()
      else return
      e.preventDefault()
      e.stopPropagation()
    }
    window.addEventListener("keydown", onKey, true)
    return () => window.removeEventListener("keydown", onKey, true)
  }, [story.playing, next, stop])

  const persona = useSession((s) => s.persona)
  if (!story.playing) return null
  const chapter = STEPS[story.step]?.chapter ?? 0
  return (
    <>
      {story.target && <Spotlight target={story.target} interactive={false} shadeClassName="bg-black/30" />}
      <div
        role="region"
        aria-label="Story mode"
        className="fixed bottom-5 left-1/2 z-[95] w-[min(920px,calc(100vw-24px))] -translate-x-1/2 rounded-2xl border border-border bg-popover/95 px-5 py-3.5 shadow-2xl backdrop-blur"
      >
        <div className="flex items-center gap-3">
          <AiMark className="size-4" active={story.busy} />
          <span className="text-2xs font-medium tracking-wide text-fg-3 uppercase">
            Story · {chapter + 1} of {CHAPTERS.length} · <span className="text-foreground">{CHAPTERS[chapter]}</span>
          </span>
          {persona && (
            <span className="hidden truncate rounded-full border border-border px-2 py-0.5 text-2xs text-fg-2 sm:inline">
              Seat: {persona.name} · {persona.title}
            </span>
          )}
          <span className="ml-auto flex items-center gap-0.5">
            <BarButton label={story.paused ? "Play (Space)" : "Pause (Space)"} onClick={() => story.set({ paused: !story.paused })}>
              {story.paused ? <PlayIcon weight="fill" /> : <PauseIcon weight="fill" />}
            </BarButton>
            <BarButton label="Next (→)" onClick={next}>
              <SkipForwardIcon weight="fill" />
            </BarButton>
            <BarButton label="Skip this chapter" onClick={skipChapter}>
              <FastForwardIcon weight="fill" />
            </BarButton>
            <BarButton label={story.muted ? "Unmute narration" : "Mute narration"} onClick={() => story.set({ muted: !story.muted })}>
              {story.muted ? <SpeakerSlashIcon /> : <SpeakerHighIcon />}
            </BarButton>
            <BarButton label="Exit the story (Esc): the day stays as it is" onClick={stop}>
              <XIcon />
            </BarButton>
          </span>
        </div>
        <div className="mt-2 flex gap-1" aria-hidden="true">
          {CHAPTERS.map((c, i) => (
            <span key={c} className={cn("h-1 flex-1 rounded-full transition-colors", i < chapter ? "bg-brand" : i === chapter ? "bg-brand/60" : "bg-border")} />
          ))}
        </div>
        <p key={story.caption} className="mt-2.5 min-h-[2.75rem] text-[0.95rem] leading-relaxed text-foreground motion-safe:animate-in motion-safe:fade-in-0" aria-live="polite">
          {story.error ? <span className="text-danger">{story.error}</span> : story.busy && !story.caption ? "…" : story.caption}
        </p>
      </div>
    </>
  )
}

function BarButton({ label, onClick, children }: { label: string; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      type="button"
      onClick={onClick}
      title={label}
      aria-label={label}
      className="grid size-8 place-items-center rounded-md text-fg-2 transition-colors hover:bg-surface-3 hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none [&_svg]:size-4"
    >
      {children}
    </button>
  )
}

/** The seat-switch title card story mode shows between seats. */
export function SeatSwitch() {
  const card = useStory((s) => s.seatCard)
  return (
    <div className="grid min-h-dvh place-items-center bg-background">
      {card && (
        <div className="text-center motion-safe:animate-in motion-safe:fade-in-0 motion-safe:zoom-in-95">
          <p className="text-2xs font-medium tracking-[0.2em] text-fg-3 uppercase">Now in the seat of</p>
          <p className="mt-3 text-3xl font-semibold tracking-[-0.02em] text-foreground">{card.name}</p>
          <p className="mt-1 text-base text-fg-2">{card.title}</p>
          <p className="mx-auto mt-4 max-w-sm text-sm text-fg-3">{card.description}</p>
        </div>
      )}
    </div>
  )
}
