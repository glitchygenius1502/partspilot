import { ArrowRightIcon, PlayCircleIcon } from "@phosphor-icons/react"
import { motion, MotionConfig } from "motion/react"
import { Link } from "react-router"

import { AiMark } from "@/components/brand/AiMark"
import { Button } from "@/components/ui/button"
import type { S } from "@/lib/api/types"
import { requestStory } from "@/lib/story"

import { AgentSection } from "./AgentSection"
import { Aurora, Grid } from "@/components/brand/Backdrop"
import { LoopSection } from "./LoopSection"
import { ResultsSection } from "./ResultsSection"
import { Reveal, SectionHead } from "./Reveal"
import { SeatsSection } from "./SeatsSection"

type Summary = S["PublicSummary"]

const pct = (v: number) => `${Math.round(v * 100)}%`
/** One decimal, rounded half up (2.15 → "2.2"; toFixed would give float's "2.1"). */
const one = (v: number) => (Math.round(v * 10 + 1e-9) / 10).toFixed(1)
const EASE = [0.16, 1, 0.3, 1] as const

function Problem({ s }: { s: Summary | undefined }) {
  const stalls = s ? Math.round(s.stalls_per_day.before) : 13
  const missed = s ? 1 - s.promises_kept.before : 0.27
  return (
    <section className="relative border-b border-border bg-surface">
      <div className="mx-auto grid max-w-7xl gap-12 px-5 py-24 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <SectionHead
          eyebrow="The problem"
          title={
            <>
              The part is found missing <span className="text-danger">when the car is already on the lift.</span>
            </>
          }
          lede="A tech pulls the old pads, walks to the shelf, and the last set is gone. The bay sits idle while someone phones round, the car misses its promise, and so does every job after it."
        />
        <div className="grid content-center items-start gap-4 sm:grid-cols-3">
          <Reveal className="rounded-2xl border border-border bg-background/60 p-5">
            <div className="font-mono text-5xl font-semibold tracking-[-0.04em] tabular">{s ? one(s.stalls_per_day.before) : "—"}</div>
            <div className="mt-2 text-sm font-medium">jobs stalled a day</div>
            <div className="mt-0.5 text-xs text-fg-3">at one busy store, before PartsPilot</div>
            <div className="mt-5 grid grid-cols-8 gap-1" aria-hidden="true">
              {Array.from({ length: 24 }, (_, i) => (
                <span key={i} className={`h-2.5 rounded-[2px] ${i < stalls ? "bg-danger/80" : "bg-surface-3"}`} />
              ))}
            </div>
          </Reveal>
          <Reveal delay={0.08} className="rounded-2xl border border-border bg-background/60 p-5">
            <div className="font-mono text-5xl font-semibold tracking-[-0.04em] tabular">{s ? Math.round(s.minutes_to_source.before) : "—"}<span className="ml-1 text-2xl text-fg-3">min</span></div>
            <div className="mt-2 text-sm font-medium">to find a source</div>
            <div className="mt-0.5 text-xs text-fg-3">median, once someone notices</div>
            <div className="mt-5 h-2.5 overflow-hidden rounded-full bg-surface-3" aria-hidden="true">
              <motion.span
                className="block h-full rounded-full bg-danger/80"
                initial={{ width: 0 }}
                whileInView={{ width: `${Math.min(100, ((s?.minutes_to_source.before ?? 48) / 60) * 100)}%` }}
                viewport={{ once: true }}
                transition={{ duration: 1.2, ease: EASE }}
              />
            </div>
            <div className="mt-1 flex justify-between font-mono text-[0.625rem] text-fg-4" aria-hidden="true">
              <span>0</span>
              <span>60 min</span>
            </div>
          </Reveal>
          <Reveal delay={0.16} className="rounded-2xl border border-border bg-background/60 p-5">
            <div className="font-mono text-5xl font-semibold tracking-[-0.04em] tabular">{s ? pct(missed) : "—"}</div>
            <div className="mt-2 text-sm font-medium">of promise times missed</div>
            <div className="mt-0.5 text-xs text-fg-3">customers waiting at the counter</div>
            <div className="mt-5 grid grid-cols-10 gap-1" aria-hidden="true">
              {Array.from({ length: 20 }, (_, i) => (
                <span key={i} className={`h-2.5 rounded-full ${i < Math.round(missed * 20) ? "bg-danger/80" : "bg-surface-3"}`} />
              ))}
            </div>
          </Reveal>
        </div>
      </div>
    </section>
  )
}

function Architecture() {
  const engines: [string, string][] = [
    ["Detector", "Availability at need time, P80 delivery risk, phantom stock"],
    ["Sourcing", "Six tiers, equivalents, agent-to-agent negotiation"],
    ["Optimizer", "CP-SAT re-sequencing with churn and promise costs"],
    ["Policy + audit", "Tiers, guardrails, SHA-256 chained log, undo"],
  ]
  return (
    <section id="architecture" className="relative border-b border-border">
      <div className="mx-auto max-w-7xl px-5 py-24">
        <SectionHead eyebrow="Architecture" title="Engines do the math. The model talks." lede="Every number on screen comes from an engine; the language model understands people, picks the tool, and explains." />
        <Reveal className="mt-14 grid gap-4 text-sm lg:grid-cols-[1fr_auto_2fr_auto_1fr] lg:items-stretch">
          <div className="rounded-2xl border border-border bg-surface/80 p-5">
            <div className="font-mono text-2xs tracking-[0.16em] text-fg-3 uppercase">In</div>
            <ul className="mt-3 space-y-2 text-fg-2">
              <li>Tekion ARC events: bookings, write-ups, findings, receipts</li>
              <li>Store stock, reservations and inbound</li>
              <li>Sister stores and network partners</li>
            </ul>
          </div>
          <span aria-hidden="true" className="hidden items-center lg:flex">
            <span className="relative h-px w-10 overflow-hidden bg-border-strong">
              <span className="absolute -top-px h-[3px] w-4 rounded-full bg-brand motion-safe:[animation:flow-x_2.4s_linear_infinite]" />
            </span>
          </span>
          <div className="grid gap-3 sm:grid-cols-2">
            {engines.map(([t, b]) => (
              <div key={t} className="rounded-2xl border border-border bg-surface/80 p-4">
                <div className="font-semibold">{t}</div>
                <div className="mt-1 text-fg-2">{b}</div>
              </div>
            ))}
            <div className="ring-ai rounded-2xl p-4 sm:col-span-2">
              <div className="flex items-center gap-2 font-semibold">
                <AiMark className="size-4" /> Agent layer
              </div>
              <div className="mt-1 text-fg-2">Gemini tool loop and Gemini Live voice over the engines' tools; an offline fallback; an MCP server</div>
            </div>
          </div>
          <span aria-hidden="true" className="hidden items-center lg:flex">
            <span className="relative h-px w-10 overflow-hidden bg-border-strong">
              <span className="absolute -top-px h-[3px] w-4 rounded-full bg-brand motion-safe:[animation:flow-x_2.4s_linear_-1.2s_infinite]" />
            </span>
          </span>
          <div className="rounded-2xl border border-border bg-surface/80 p-5">
            <div className="font-mono text-2xs tracking-[0.16em] text-fg-3 uppercase">Out</div>
            <ul className="mt-3 space-y-2 text-fg-2">
              <li>Transfers, orders, texts and plans, approved per policy</li>
              <li>A live board, inbox and audit trail</li>
              <li>Phones for techs, the lot and customers</li>
            </ul>
          </div>
        </Reveal>
        <p className="mt-6 font-mono text-2xs tracking-[0.12em] text-fg-3 uppercase">FastAPI · OR-Tools CP-SAT · Google Gemini · React, TypeScript, Tailwind · synthetic data only</p>
      </div>
    </section>
  )
}

function FinalCall() {
  return (
    <section className="relative overflow-hidden">
      <Aurora intensity={0.9} />
      <Grid className="[mask-image:radial-gradient(ellipse_at_50%_50%,black,transparent_70%)]" />
      <Reveal className="relative mx-auto flex max-w-4xl flex-col items-center px-5 py-28 text-center">
        <h2 className="text-[clamp(2.25rem,5vw,4rem)] leading-[1.02] font-semibold tracking-[-0.04em] text-balance">
          See a whole day <span className="text-grad">in ten minutes.</span>
        </h2>
        <p className="mt-5 max-w-xl text-lg text-fg-2">Pick a seat, play the morning, throw in a curveball, and watch the shop re-plan itself.</p>
        <div className="mt-9 flex flex-wrap justify-center gap-3">
          <Button asChild size="lg" className="h-12 rounded-xl px-6 text-base shadow-[0_10px_40px_-10px_var(--brand)]">
            <Link to="/start">
              Launch the live demo <ArrowRightIcon />
            </Link>
          </Button>
          <Button size="lg" variant="outline" className="ring-ai h-12 gap-2 rounded-xl px-5 text-base" onClick={requestStory}>
            <PlayCircleIcon weight="fill" /> Play the 3-minute story
          </Button>
        </div>
      </Reveal>
    </section>
  )
}

/** Everything under the hero, in its own chunk: it loads right after the first screen has painted. */
export function BelowFold({ s }: { s: Summary | undefined }) {
  return (
    <MotionConfig reducedMotion="user">
      <Problem s={s} />
      <LoopSection />
      <ResultsSection s={s} />
      <SeatsSection />
      <AgentSection s={s} />
      <Architecture />
      <FinalCall />
    </MotionConfig>
  )
}
