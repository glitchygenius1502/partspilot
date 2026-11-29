import { useId } from "react"

import { cn } from "@/lib/utils"

/**
 * The agent's signature: a gradient orbit with a satellite.
 * Used ONLY where PartsPilot itself is speaking, proposing or acting.
 */
export function AiMark({ className, active = false }: { className?: string; active?: boolean }) {
  const id = useId()
  return (
    <svg viewBox="0 0 16 16" className={cn("size-4 shrink-0", className)} aria-hidden="true">
      <defs>
        <linearGradient id={`${id}-g`} x1="0" y1="0" x2="16" y2="16" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="var(--ai-1)" />
          <stop offset="0.45" stopColor="var(--ai-2)" />
          <stop offset="0.75" stopColor="var(--ai-3)" />
          <stop offset="1" stopColor="var(--ai-4)" />
        </linearGradient>
      </defs>
      <circle cx="8" cy="8" r="5.25" fill="none" stroke={`url(#${id}-g)`} strokeWidth="1.6" />
      <circle cx="8" cy="8" r="2.1" fill={`url(#${id}-g)`} />
      <circle
        cx="12.6"
        cy="4.2"
        r="1.35"
        fill={`url(#${id}-g)`}
        className={cn(active && "origin-center animate-spin [animation-duration:2.4s]")}
        style={active ? { transformOrigin: "8px 8px" } : undefined}
      />
    </svg>
  )
}

/** Inline chip that attributes something to the agent ("Proposed by PartsPilot"). */
export function AiAttribution({ children = "PartsPilot", className }: { children?: React.ReactNode; className?: string }) {
  return (
    <span
      className={cn(
        "ring-ai inline-flex h-5 items-center gap-1 rounded-sm px-1.5 text-2xs font-medium whitespace-nowrap text-foreground",
        className
      )}
    >
      <AiMark className="size-3" />
      {children}
    </span>
  )
}
