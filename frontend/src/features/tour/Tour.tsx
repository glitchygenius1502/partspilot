import { ArrowLeftIcon, ArrowRightIcon, CompassIcon, XIcon } from "@phosphor-icons/react"
import { useCallback, useEffect, useRef, useState } from "react"
import { useLocation } from "react-router"

import { AiMark } from "@/components/brand/AiMark"
import { Button } from "@/components/ui/button"
import { useHelp } from "@/lib/help"
import { useTour, useTourMuted } from "@/lib/tour"
import { useSession } from "@/lib/session"
import { cn } from "@/lib/utils"

import { Spotlight } from "./Spotlight"
import { tourFor, type TourDef } from "./steps"

function Invitation({ tour, onStart, onSkip }: { tour: TourDef; onStart: () => void; onSkip: () => void }) {
  // An offer, not an interruption: it never takes focus, and it steps aside the moment someone
  // starts working (a click elsewhere, or Escape). The tour stays under Help.
  const box = useRef<HTMLDivElement>(null)
  const skip = useRef(onSkip)
  skip.current = onSkip
  useEffect(() => {
    const away = (e: PointerEvent) => {
      if (box.current && e.target instanceof Node && !box.current.contains(e.target)) skip.current()
    }
    const esc = (e: KeyboardEvent) => e.key === "Escape" && skip.current()
    document.addEventListener("pointerdown", away, true)
    document.addEventListener("keydown", esc)
    return () => {
      document.removeEventListener("pointerdown", away, true)
      document.removeEventListener("keydown", esc)
    }
  }, [])
  return (
    <div
      ref={box}
      role="dialog"
      aria-modal="false"
      aria-label="Take a tour"
      className="fixed right-4 bottom-4 z-[80] w-[min(340px,calc(100vw-32px))] rounded-xl border border-border bg-popover p-4 shadow-2xl motion-safe:animate-in motion-safe:fade-in-0 motion-safe:slide-in-from-bottom-4"
    >
      <div className="flex items-start gap-3">
        <span className="ring-ai flex size-8 shrink-0 items-center justify-center rounded-md">
          <CompassIcon className="size-4 text-foreground" />
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-sm font-medium text-foreground">New here?</p>
          <p className="mt-0.5 text-xs text-fg-2">{tour.intro} You can skip it and find it later under Help.</p>
          <div className="mt-3 flex gap-2">
            <Button size="sm" onClick={onStart}>
              Take the tour
            </Button>
            <Button size="sm" variant="ghost" onClick={onSkip}>
              Skip
            </Button>
          </div>
        </div>
      </div>
    </div>
  )
}

/** Mount once near the root: offers the current seat's tour on first visit and runs it. */
export function TourHost() {
  const persona = useSession((s) => s.persona)
  const { pathname } = useLocation()
  const tour = tourFor(persona?.role, pathname)
  const seat = persona ? `${persona.id}` : null
  const { offered, active, step, setOffered, start, go, stop } = useTour()
  const muted = useTourMuted((s) => s.muted)
  const register = useHelp((s) => s.register)
  // Let the screen render (and its data load) before offering anything.
  const screen = `${pathname}|${seat}`
  const [readyFor, setReadyFor] = useState<string | null>(null)
  useEffect(() => {
    const id = window.setTimeout(() => setReadyFor(screen), 1600)
    return () => window.clearTimeout(id)
  }, [screen])
  const ready = readyFor === screen

  const begin = useCallback(() => seat && start(seat), [seat, start])
  useEffect(() => {
    register("tour", tour && seat ? begin : null)
    return () => register("tour", null)
  }, [tour, seat, begin, register])

  const running = !!tour && !!seat && active === seat && !muted
  const steps = tour?.steps ?? []
  const current = running ? steps[step] : undefined

  useEffect(() => {
    if (!running) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") stop(false)
      else if (e.key === "ArrowRight" || e.key === "Enter") {
        if (step + 1 < steps.length) go(step + 1)
        else stop(true)
      } else if (e.key === "ArrowLeft" && step > 0) go(step - 1)
      else return
      e.preventDefault()
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [running, step, steps.length, go, stop])

  // A step whose target isn't on screen (e.g. a seat without that button) is skipped.
  useEffect(() => {
    if (!current) return
    const id = window.setTimeout(() => {
      if (document.querySelector(current.target)) return
      if (step + 1 < steps.length) go(step + 1)
      else stop(true)
    }, 400)
    return () => window.clearTimeout(id)
  }, [current, step, steps.length, go, stop])

  if (!tour || !seat || muted) return null
  if (!running) {
    if (!ready || offered[seat]) return null
    return <Invitation tour={tour} onStart={begin} onSkip={() => setOffered(seat)} />
  }
  if (!current) return null
  // Count only the steps this screen can show right now (a fresh day has no shelf counts yet).
  const shown = steps.map((x, i) => ({ i, on: i === step || !!document.querySelector(x.target) })).filter((x) => x.on)
  const pos = shown.findIndex((x) => x.i === step)
  const last = pos === shown.length - 1
  const next = shown[pos + 1]?.i
  const prev = pos > 0 ? shown[pos - 1]?.i : undefined
  return (
    <Spotlight target={current.target} onBackdrop={() => undefined}>
      <div className="flex items-start gap-2">
        <AiMark className="mt-0.5 size-4" />
        <div className="min-w-0 flex-1">
          <p className="text-sm font-semibold text-foreground">{current.title}</p>
          <p className="mt-1 text-sm leading-relaxed text-fg-2">{current.body}</p>
        </div>
        <button type="button" onClick={() => stop(false)} className="-mt-1 -mr-1 rounded-sm p-1 text-fg-3 hover:text-foreground" aria-label="Skip the tour">
          <XIcon className="size-4" />
        </button>
      </div>
      <div className="mt-4 flex items-center gap-2">
        <span className="flex gap-1" aria-label={`Step ${pos + 1} of ${shown.length}`}>
          {shown.map((x) => (
            <span key={x.i} className={cn("h-1.5 rounded-full transition-all", x.i === step ? "w-4 bg-brand" : "w-1.5 bg-border-strong")} />
          ))}
        </span>
        <span className="ml-auto flex gap-1.5">
          {prev != null && (
            <Button size="sm" variant="ghost" onClick={() => go(prev)}>
              <ArrowLeftIcon /> Back
            </Button>
          )}
          <Button size="sm" onClick={() => (last || next == null ? stop(true) : go(next))} autoFocus>
            {last ? "Done" : "Next"} {!last && <ArrowRightIcon />}
          </Button>
        </span>
      </div>
    </Spotlight>
  )
}
