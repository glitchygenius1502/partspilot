import { motion } from "motion/react"
import type { ReactNode } from "react"

import { cn } from "@/lib/utils"

/** Fades up into place the first time it scrolls into view (instantly with reduced motion). */
export function Reveal({ children, className, delay = 0, as = "div" }: { children: ReactNode; className?: string; delay?: number; as?: "div" | "li" }) {
  const Tag = as === "li" ? motion.li : motion.div
  return (
    <Tag
      className={className}
      initial={{ opacity: 0, y: 18 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, amount: 0.25 }}
      transition={{ duration: 0.6, delay, ease: [0.16, 1, 0.3, 1] }}
    >
      {children}
    </Tag>
  )
}

/** Section opener: a small label, a big statement, an optional line under it. */
export function SectionHead({ eyebrow, title, lede, className }: { eyebrow: string; title: ReactNode; lede?: ReactNode; className?: string }) {
  return (
    <Reveal className={cn("max-w-3xl", className)}>
      <p className="font-mono text-xs tracking-[0.18em] text-brand-ink uppercase">{eyebrow}</p>
      <h2 className="mt-3 text-[clamp(2rem,4vw,3.25rem)] leading-[1.05] font-semibold tracking-[-0.035em] text-balance">{title}</h2>
      {lede && <p className="mt-4 text-lg leading-relaxed text-pretty text-fg-2">{lede}</p>}
    </Reveal>
  )
}
