import { animate, useReducedMotion } from "motion/react"
import { useEffect, useRef, useState } from "react"

const NUMBER = /^(.*?)(-?\d[\d,]*(?:\.\d+)?)(.*)$/

type Parsed = { prefix: string; n: number; suffix: string; decimals: number; grouped: boolean }

function parse(text: string): Parsed | null {
  const m = NUMBER.exec(text)
  if (!m) return null
  const [, prefix = "", digits = "", suffix = ""] = m
  return {
    prefix,
    n: Number(digits.replace(/,/g, "")),
    suffix,
    decimals: digits.includes(".") ? (digits.split(".")[1]?.length ?? 0) : 0,
    grouped: digits.includes(","),
  }
}

function format(n: number, p: Parsed): string {
  const body = p.grouped
    ? Math.abs(n).toLocaleString("en-US", { minimumFractionDigits: p.decimals, maximumFractionDigits: p.decimals })
    : Math.abs(n).toFixed(p.decimals)
  return `${n < 0 ? "-" : ""}${body}`
}

export type Delta = { amount: number; text: string }

/**
 * A number that rolls to its new value, so a change is seen rather than missed. Text that isn't a
 * number ("…"), a change of unit, or reduced motion: it just shows the new value. Screen readers
 * always get the final value, never the frames in between.
 */
export function AnimatedValue({ value, onDelta }: { value: string; onDelta?: (d: Delta) => void }) {
  const reduce = useReducedMotion()
  const [shown, setShown] = useState(value)
  const prev = useRef(value)
  const report = useRef(onDelta)
  report.current = onDelta
  useEffect(() => {
    const from = parse(prev.current)
    const to = parse(value)
    prev.current = value
    if (!from || !to || from.prefix !== to.prefix || from.suffix !== to.suffix || from.n === to.n) {
      setShown(value)
      return
    }
    const amount = to.n - from.n
    report.current?.({ amount, text: `${amount > 0 ? "+" : "−"}${to.prefix}${format(Math.abs(amount), to)}${to.suffix}` })
    if (reduce) {
      setShown(value)
      return
    }
    const run = animate(from.n, to.n, {
      duration: 0.75,
      ease: [0.16, 1, 0.3, 1],
      onUpdate: (v) => setShown(`${to.prefix}${format(v, to)}${to.suffix}`),
      onComplete: () => setShown(value),
    })
    return () => run.stop()
  }, [value, reduce])
  return (
    <>
      <span aria-hidden="true">{shown}</span>
      <span className="sr-only">{value}</span>
    </>
  )
}
