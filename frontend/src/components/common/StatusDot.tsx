import { cn } from "@/lib/utils"

export type Tone = "ok" | "warn" | "danger" | "info" | "neutral" | "brand"

const toneClass: Record<Tone, string> = {
  ok: "bg-ok",
  warn: "bg-warn",
  danger: "bg-danger",
  info: "bg-info",
  neutral: "bg-fg-4",
  brand: "bg-brand",
}

export function StatusDot({ tone, pulse = false, className }: { tone: Tone; pulse?: boolean; className?: string }) {
  return (
    <span className={cn("relative inline-flex size-2 shrink-0", className)} aria-hidden="true">
      {pulse && <span className={cn("absolute inset-0 animate-ping rounded-full opacity-60", toneClass[tone])} />}
      <span className={cn("relative inline-flex size-2 rounded-full", toneClass[tone])} />
    </span>
  )
}
