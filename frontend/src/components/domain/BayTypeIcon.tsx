import type { BayType } from "@/lib/api/types"
import { cn } from "@/lib/utils"

type IconProps = { className?: string; title?: string }

const base = "size-4 shrink-0"
const stroke = {
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.5,
  strokeLinecap: "round" as const,
  strokeLinejoin: "round" as const,
}

/** Two-post lift: posts, arms, and the vehicle line. */
export function LiftIcon({ className, title }: IconProps) {
  return (
    <svg viewBox="0 0 20 20" className={cn(base, className)} role={title ? "img" : undefined} aria-label={title}>
      <path {...stroke} d="M3 17.5V3.5M17 17.5V3.5M3 10.5h4M13 10.5h4M5.5 8.5h9l-1-2.5h-7z" />
      <path {...stroke} d="M1.5 17.5h17" />
    </svg>
  )
}

/** Express lane: drive-on lift with an oil drop. */
export function ExpressIcon({ className, title }: IconProps) {
  return (
    <svg viewBox="0 0 20 20" className={cn(base, className)} role={title ? "img" : undefined} aria-label={title}>
      <path {...stroke} d="M10 2.5c-1.9 2.4-3 4-3 5.4a3 3 0 0 0 6 0c0-1.4-1.1-3-3-5.4z" />
      <path {...stroke} d="M2.5 14.5h15M4 14.5v3M16 14.5v3" />
    </svg>
  )
}

/** Alignment rack: wheel with toe/camber crosshair. */
export function AlignmentIcon({ className, title }: IconProps) {
  return (
    <svg viewBox="0 0 20 20" className={cn(base, className)} role={title ? "img" : undefined} aria-label={title}>
      <circle {...stroke} cx="10" cy="10" r="6" />
      <circle {...stroke} cx="10" cy="10" r="2" />
      <path {...stroke} d="M10 1.5v3M10 15.5v3M1.5 10h3M15.5 10h3" />
    </svg>
  )
}

/** EV / high-voltage bay: bolt inside a bay outline. */
export function EvBayIcon({ className, title }: IconProps) {
  return (
    <svg viewBox="0 0 20 20" className={cn(base, className)} role={title ? "img" : undefined} aria-label={title}>
      <path {...stroke} d="M3 17.5V5.5l7-3 7 3v12" />
      <path {...stroke} d="M10.8 7l-3 4.3h2.6l-1 3.7 3.1-4.4H9.9z" />
    </svg>
  )
}

export function BayTypeIcon({ type, className }: { type: BayType; className?: string }) {
  switch (type) {
    case "express":
      return <ExpressIcon className={className} title="Express lane" />
    case "alignment":
      return <AlignmentIcon className={className} title="Alignment rack" />
    case "ev_hv":
      return <EvBayIcon className={className} title="EV / high-voltage bay" />
    default:
      return <LiftIcon className={className} title="General lift" />
  }
}

export const BAY_TYPE_LABEL: Record<BayType, string> = {
  general: "General lift",
  express: "Express lane",
  alignment: "Alignment rack",
  ev_hv: "EV / HV bay",
}
