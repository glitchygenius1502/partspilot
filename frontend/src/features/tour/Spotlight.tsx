import { useEffect, useLayoutEffect, useRef, useState } from "react"
import { createPortal } from "react-dom"

import { cn } from "@/lib/utils"

type Rect = { top: number; left: number; width: number; height: number }
const PAD = 6
const GAP = 12

function rectOf(selector: string | null): Rect | null {
  if (!selector) return null
  const el = document.querySelector(selector)
  if (!el) return null
  const r = el.getBoundingClientRect()
  if (r.width === 0 && r.height === 0) return null
  return { top: r.top - PAD, left: r.left - PAD, width: r.width + PAD * 2, height: r.height + PAD * 2 }
}

/** Keep a target's on-screen box current (layout shifts, scrolling, live data). */
function useTargetRect(selector: string | null): Rect | null {
  const [rect, setRect] = useState<Rect | null>(() => rectOf(selector))
  useEffect(() => {
    let raf = 0
    let last = ""
    const tick = () => {
      const r = rectOf(selector)
      const key = r ? `${Math.round(r.top)}:${Math.round(r.left)}:${Math.round(r.width)}:${Math.round(r.height)}` : "none"
      if (key !== last) {
        last = key
        setRect(r)
      }
      raf = window.requestAnimationFrame(tick)
    }
    tick()
    return () => window.cancelAnimationFrame(raf)
  }, [selector])
  return rect
}

/** Dim the page except one element, and put a callout next to it.
 *  `interactive`: the dimmed page swallows clicks (the tour); otherwise clicks pass through (story). */
export function Spotlight({
  target,
  children,
  interactive = true,
  onBackdrop,
  calloutClassName,
  shadeClassName = "bg-black/55",
}: {
  target: string | null
  children?: React.ReactNode
  interactive?: boolean
  onBackdrop?: () => void
  calloutClassName?: string
  shadeClassName?: string
}) {
  const rect = useTargetRect(target)
  const callout = useRef<HTMLDivElement>(null)
  const [pos, setPos] = useState<{ top: number; left: number } | null>(null)

  useEffect(() => {
    if (!target) return
    document.querySelector(target)?.scrollIntoView({ block: "center", inline: "nearest", behavior: "smooth" })
  }, [target])

  useLayoutEffect(() => {
    const box = callout.current
    if (!box) return
    const w = box.offsetWidth
    const h = box.offsetHeight
    const vw = window.innerWidth
    const vh = window.innerHeight
    if (!rect) {
      setPos({ top: vh / 2 - h / 2, left: vw / 2 - w / 2 })
      return
    }
    const below = rect.top + rect.height + GAP
    const above = rect.top - GAP - h
    const right = rect.left + rect.width + GAP
    const left = rect.left - GAP - w
    let top: number
    let x: number
    if (below + h <= vh - 8) [top, x] = [below, rect.left]
    else if (above >= 8) [top, x] = [above, rect.left]
    else if (right + w <= vw - 8) [top, x] = [rect.top, right]
    else if (left >= 8) [top, x] = [rect.top, left]
    else [top, x] = [vh - h - 16, vw / 2 - w / 2]
    setPos({ top: Math.max(8, Math.min(top, vh - h - 8)), left: Math.max(8, Math.min(x, vw - w - 8)) })
  }, [rect, children])

  const shade = cn("fixed transition-all duration-300 ease-out", shadeClassName)
  const pass = interactive ? "pointer-events-auto" : "pointer-events-none"
  return createPortal(
    <div className="pointer-events-none fixed inset-0 z-[90]" aria-hidden={!children}>
      {rect ? (
        <>
          <div className={cn(shade, pass)} style={{ top: 0, left: 0, right: 0, height: Math.max(0, rect.top) }} onClick={onBackdrop} />
          <div className={cn(shade, pass)} style={{ top: rect.top + rect.height, left: 0, right: 0, bottom: 0 }} onClick={onBackdrop} />
          <div className={cn(shade, pass)} style={{ top: rect.top, left: 0, width: Math.max(0, rect.left), height: rect.height }} onClick={onBackdrop} />
          <div className={cn(shade, pass)} style={{ top: rect.top, left: rect.left + rect.width, right: 0, height: rect.height }} onClick={onBackdrop} />
          <div
            className="fixed rounded-lg border-2 border-brand/80 bg-transparent shadow-[0_0_0_4px_color-mix(in_oklab,var(--brand)_18%,transparent),0_0_36px_6px_color-mix(in_oklab,var(--brand)_28%,transparent)] transition-all duration-300 ease-out"
            style={{ top: rect.top, left: rect.left, width: rect.width, height: rect.height }}
          />
        </>
      ) : (
        <div className={cn("fixed inset-0", shadeClassName, pass)} onClick={onBackdrop} />
      )}
      {children && (
        <div
          ref={callout}
          role="dialog"
          aria-modal={interactive}
          className={cn(
            "pointer-events-auto fixed w-[min(360px,calc(100vw-24px))] rounded-xl border border-border bg-popover p-4 text-popover-foreground shadow-2xl transition-[top,left,opacity] duration-300 ease-out",
            !pos && "opacity-0",
            calloutClassName
          )}
          style={pos ?? { top: -9999, left: -9999 }}
        >
          {children}
        </div>
      )}
    </div>,
    document.body
  )
}
