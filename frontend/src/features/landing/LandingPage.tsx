import { ArrowRightIcon, PlayCircleIcon } from "@phosphor-icons/react"
import { useQuery } from "@tanstack/react-query"
import { lazy, Suspense, useEffect, useState } from "react"
import { Link } from "react-router"

import { Wordmark } from "@/components/brand/Logo"
import { Button } from "@/components/ui/button"
import { api } from "@/lib/api/client"
import type { S } from "@/lib/api/types"
import { requestStory } from "@/lib/story"

import { Aurora, Grid } from "@/components/brand/Backdrop"
import { inr } from "@/lib/time"

// The first screen paints from this chunk alone; the animated window and everything under the
// hero arrive right after, in their own chunks.
const HeroShowcase = lazy(() => import("./HeroShowcase").then((m) => ({ default: m.HeroShowcase })))
const BelowFold = lazy(() => import("./BelowFold").then((m) => ({ default: m.BelowFold })))

/**
 * True a moment after the first screen has painted: only then do the heavier chunks (the animated
 * window, everything under the hero) start loading, so the headline never queues behind them on a
 * slow connection. The window's glass stand-in holds its place meanwhile.
 */
function usePainted(): boolean {
  const [painted, setPainted] = useState(false)
  useEffect(() => {
    let timer = 0
    const frame = requestAnimationFrame(() => (timer = window.setTimeout(() => setPainted(true), 300)))
    return () => {
      cancelAnimationFrame(frame)
      window.clearTimeout(timer)
    }
  }, [])
  return painted
}

type Summary = S["PublicSummary"]

const money = (v: number) => inr.format(Math.round(v))
const pct = (v: number) => `${Math.round(v * 100)}%`

function useSummary() {
  return useQuery({ queryKey: ["public-summary"], queryFn: () => api.get<Summary>("/api/public/summary"), staleTime: 300_000 })
}


const STACK = ["Tekion ARC events", "OR-Tools CP-SAT", "Gemini + Gemini Live", "Model Context Protocol", "WCAG 2.1 AA", "Tamper-evident audit"]

function Hero({ s, painted }: { s: Summary | undefined; painted: boolean }) {
  const stand = <div className="glass aspect-[16/11] rounded-2xl opacity-60" aria-hidden="true" />
  return (
    <section className="relative overflow-hidden border-b border-border">
      <Aurora />
      <Grid />
      <div className="relative mx-auto grid max-w-7xl items-center gap-16 px-5 pt-16 pb-24 lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)] lg:pt-24 lg:pb-32">
        <div>
          <p style={{ animationDelay: "0ms" }} className="rise glass mb-7 inline-flex items-center gap-2 rounded-full px-3 py-1 text-xs text-fg-2">
            <span className="relative flex size-1.5">
              <span className="absolute inline-flex size-full rounded-full bg-brand opacity-70 motion-safe:animate-ping" />
              <span className="relative inline-flex size-1.5 rounded-full bg-brand" />
            </span>
            Service Parts Shortage Resolver · built on Tekion ARC
          </p>
          <h1 className="text-[clamp(3rem,6.4vw,5.6rem)] leading-[0.95] font-semibold tracking-[-0.045em] text-balance">
            Keep <span className="text-grad">every bay</span> earning.
          </h1>
          <p className="mt-7 max-w-xl text-lg leading-relaxed text-pretty text-fg-2 sm:text-xl">
            PartsPilot catches the missing part before the car is on the lift, finds it across the dealer group, and re-plans the shop so no
            bay sits idle. People approve; it does the legwork.
          </p>
          <div style={{ animationDelay: "120ms" }} className="rise mt-9 flex flex-wrap items-center gap-3">
            <Button asChild size="lg" className="h-12 rounded-xl px-6 text-base shadow-[0_10px_40px_-10px_var(--brand)] transition-shadow hover:shadow-[0_14px_50px_-8px_var(--brand)]">
              <Link to="/start">
                Launch the live demo <ArrowRightIcon />
              </Link>
            </Button>
            <Button size="lg" variant="outline" className="ring-ai h-12 gap-2 rounded-xl px-5 text-base" onClick={requestStory}>
              <PlayCircleIcon weight="fill" /> Watch the story · 3 min
            </Button>
          </div>
          <dl style={{ animationDelay: "220ms" }} className="rise mt-10 grid max-w-lg grid-cols-3 gap-4 border-t border-border pt-6">
            {[
              { v: s ? `+${money(s.gp_per_day.mean)}` : "—", l: "a day, per store" },
              { v: s ? pct(s.promises_kept.after) : "—", l: "of promises kept" },
              { v: s ? `${s.days_won}/${s.days}` : "—", l: "days ahead" },
            ].map((k) => (
              <div key={k.l}>
                <dt className="sr-only">{k.l}</dt>
                <dd className="font-mono text-2xl font-semibold tracking-tight tabular">{k.v}</dd>
                <dd className="mt-0.5 text-xs text-fg-3">{k.l}</dd>
              </div>
            ))}
          </dl>
          <p style={{ animationDelay: "300ms" }} className="rise mt-6 text-xs text-fg-3">
            No sign-up. Each visit gets its own private, simulated dealership day.
          </p>
        </div>
        {painted ? (
          <Suspense fallback={stand}>
            <HeroShowcase />
          </Suspense>
        ) : (
          stand
        )}
      </div>
      <div className="relative border-t border-border">
        <ul className="mx-auto flex max-w-7xl flex-wrap items-center justify-center gap-x-8 gap-y-2 px-5 py-5 font-mono text-2xs tracking-[0.14em] text-fg-3 uppercase">
          {STACK.map((t) => (
            <li key={t}>{t}</li>
          ))}
        </ul>
      </div>
    </section>
  )
}

/** The front door for judges: the story in one scroll, real numbers, and a way into the live demo. */
export function LandingPage() {
  const { data: s } = useSummary()
  const painted = usePainted()
  return (
    <div className="min-h-dvh bg-background text-foreground">
      <header className="sticky top-0 z-30 border-b border-[var(--glass-line)] bg-background/70 backdrop-blur-xl">
        <div className="mx-auto flex h-16 max-w-7xl items-center gap-8 px-5">
          <Wordmark className="text-base" />
          <nav className="hidden items-center gap-6 text-sm text-fg-2 md:flex" aria-label="Sections">
            <a href="#how" className="transition-colors hover:text-foreground">How it works</a>
            <a href="#results" className="transition-colors hover:text-foreground">Results</a>
            <a href="#agent" className="transition-colors hover:text-foreground">The agent</a>
            <a href="#architecture" className="transition-colors hover:text-foreground">Architecture</a>
          </nav>
          <Button asChild size="sm" className="ml-auto rounded-lg">
            <Link to="/start">
              Launch the live demo <ArrowRightIcon />
            </Link>
          </Button>
        </div>
      </header>

      <main>
        <Hero s={s} painted={painted} />
        {painted ? (
          <Suspense fallback={<div className="min-h-dvh" />}>
            <BelowFold s={s} />
          </Suspense>
        ) : (
          <div className="min-h-dvh" />
        )}
      </main>

      <footer className="border-t border-border">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-5 py-6 text-xs text-fg-3">
          <span>PartsPilot · Team Twix (Lekhni Bakliwal, Mehak Verma · IIIT Kota) · Tek-Qubit Women of Impact 2026</span>
          <span>A hackathon prototype on synthetic data, not a Tekion product.</span>
        </div>
      </footer>
    </div>
  )
}
