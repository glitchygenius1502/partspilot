import { CheckCircleIcon, TruckIcon, WarningIcon } from "@phosphor-icons/react"
import { AnimatePresence, motion, MotionConfig } from "motion/react"
import { useState } from "react"

import { AiMark } from "@/components/brand/AiMark"
import { cn } from "@/lib/utils"

import { HeroBoard } from "./HeroBoard"

type Chip = { id: string; className: string; delay: number; tone: "danger" | "agent" | "ok"; who: string; text: string }

// What the people and agents would say at that moment, placed around the window.
const WITHOUT: Chip[] = [
  { id: "stall", className: "-bottom-14 left-4 lg:-left-8", delay: 0.2, tone: "danger", who: "Bay 2 · 8:42 AM", text: "RO 4485: pads not on the shelf. Car's already on the lift." },
]
const WITH: Chip[] = [
  { id: "caught", className: "-top-9 right-4 lg:-right-10", delay: 0.15, tone: "agent", who: "Parts agent · 7:50 AM", text: "Caught at booking: RO 4485 needs pads we don't have." },
  { id: "northgate", className: "-bottom-14 left-4 lg:-left-8", delay: 0.55, tone: "agent", who: "Northgate's agent", text: "I can send 1 set on the 9:30 shuttle." },
  { id: "applied", className: "-bottom-20 right-4 lg:-right-10", delay: 1.0, tone: "ok", who: "Alex approved · Assist mode", text: "Plan applied: 0 idle bays, 3 more jobs fit." },
]

function ChipCard({ chip }: { chip: Chip }) {
  const Icon = chip.tone === "danger" ? WarningIcon : chip.tone === "ok" ? CheckCircleIcon : chip.id === "northgate" ? TruckIcon : null
  return (
    <motion.div
      initial={{ opacity: 0, y: 10, scale: 0.96 }}
      animate={{ opacity: 1, y: 0, scale: 1, transition: { delay: chip.delay, duration: 0.45, ease: [0.16, 1, 0.3, 1] } }}
      exit={{ opacity: 0, y: -6, transition: { duration: 0.2 } }}
      className={cn(
        "glass absolute z-10 hidden w-[min(270px,70%)] rounded-xl px-3.5 py-2.5 shadow-float sm:block",
        chip.tone === "agent" && "ring-ai",
        chip.className
      )}
    >
      <div className="motion-safe:[animation:float-y_6s_ease-in-out_infinite]">
        <div className="flex items-center gap-1.5 text-[0.6875rem] font-medium text-fg-3">
          {Icon ? (
            <Icon weight="fill" className={cn("size-3.5", chip.tone === "danger" ? "text-danger" : chip.tone === "ok" ? "text-ok" : "text-ai-1")} />
          ) : (
            <AiMark className="size-3.5" />
          )}
          {chip.who}
        </div>
        <p className="mt-0.5 text-[0.8125rem] leading-snug text-foreground">{chip.text}</p>
      </div>
    </motion.div>
  )
}

/** The product, front and centre: the live board in a glass window, with the day's voices around it. */
export function HeroShowcase() {
  const [after, setAfter] = useState(false)
  const chips = after ? WITH : WITHOUT
  return (
    <MotionConfig reducedMotion="user">
      <div className="relative [perspective:1800px]">
        {/* light pooling under the window */}
        <div aria-hidden="true" className="absolute -inset-x-10 -bottom-16 h-48 rounded-full bg-[radial-gradient(closest-side,color-mix(in_oklab,var(--brand)_30%,transparent),transparent)] blur-2xl" />
        <motion.div
          initial={{ opacity: 0, rotateX: 14, rotateY: -10, y: 30 }}
          animate={{ opacity: 1, rotateX: 6, rotateY: -7, y: 0 }}
          whileHover={{ rotateX: 1, rotateY: -1 }}
          transition={{ duration: 0.9, ease: [0.16, 1, 0.3, 1] }}
          className="glass relative rounded-2xl shadow-[0_40px_120px_-30px_rgb(0_0_0/0.75)]"
          style={{ transformStyle: "preserve-3d" }}
        >
          <div className="flex items-center gap-2 border-b border-[var(--glass-line)] px-4 py-2.5">
            <span className="flex gap-1.5" aria-hidden="true">
              <span className="size-2.5 rounded-full bg-[#ff5f57]/80" />
              <span className="size-2.5 rounded-full bg-[#febc2e]/80" />
              <span className="size-2.5 rounded-full bg-[#28c840]/80" />
            </span>
            <span className="ml-2 truncate font-mono text-2xs text-fg-3">PartsPilot · Control Tower · Downtown</span>
            <span className="ml-auto flex items-center gap-1.5 rounded-full border border-[var(--glass-line)] px-2 py-0.5 text-2xs text-fg-2">
              <span className="relative flex size-1.5">
                <span className="absolute inline-flex size-full rounded-full bg-ok opacity-70 motion-safe:animate-ping" />
                <span className="relative inline-flex size-1.5 rounded-full bg-ok" />
              </span>
              Live
            </span>
          </div>
          <HeroBoard className="rounded-none border-0 bg-transparent p-4 shadow-none" onChange={setAfter} />
        </motion.div>
        <AnimatePresence>
          {chips.map((c) => (
            <ChipCard key={c.id} chip={c} />
          ))}
        </AnimatePresence>
      </div>
    </MotionConfig>
  )
}
