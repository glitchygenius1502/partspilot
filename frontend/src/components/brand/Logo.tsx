import { cn } from "@/lib/utils"

/** PartsPilot mark: a "P" whose bowl is a route, ending in a waypoint. */
export function LogoMark({ className, title = "PartsPilot" }: { className?: string; title?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={cn("size-6", className)} role="img" aria-label={title}>
      <rect x="0.75" y="0.75" width="22.5" height="22.5" rx="6.5" fill="var(--brand)" />
      <path
        d="M7.25 17.5V6.5h5.25a3.75 3.75 0 0 1 0 7.5H7.25"
        fill="none"
        stroke="var(--brand-contrast)"
        strokeWidth="2.1"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle cx="16.75" cy="17.5" r="1.65" fill="var(--brand-contrast)" />
    </svg>
  )
}

export function Wordmark({ className }: { className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-2 font-semibold tracking-[-0.01em]", className)}>
      <LogoMark className="size-[1.4em]" />
      <span>
        Parts<span className="text-fg-3">Pilot</span>
      </span>
    </span>
  )
}
