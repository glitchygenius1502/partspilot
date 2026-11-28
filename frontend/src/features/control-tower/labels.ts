import type { Checkpoint, PartCheck, RiskLevel, ROStatus } from "@/lib/api/types"
import type { Tone } from "@/components/common/StatusDot"

export const STATUS_LABEL: Record<ROStatus, string> = {
  scheduled: "Scheduled",
  checked_in: "Checked in",
  in_progress: "In progress",
  waiting_on_parts: "Waiting on parts",
  done: "Done",
  cancelled: "Cancelled",
  no_show: "No-show",
}

export const STATUS_TONE: Record<ROStatus, Tone> = {
  scheduled: "neutral",
  checked_in: "info",
  in_progress: "brand",
  waiting_on_parts: "danger",
  done: "ok",
  cancelled: "neutral",
  no_show: "neutral",
}

export const CHECKPOINT_LABEL: Record<Checkpoint, string> = {
  booking: "Caught at booking",
  write_up: "Caught at write-up",
  monitor: "Watching",
  stall: "Stalled in bay",
}

export const RISK_TONE: Record<RiskLevel, Tone> = { red: "danger", amber: "warn", green: "ok" }
export const RISK_LABEL: Record<RiskLevel, string> = { red: "Critical", amber: "At risk", green: "Ready" }

export const COVERAGE_LABEL: Record<PartCheck["coverage"], string> = {
  issued: "Issued",
  reserved: "Reserved",
  inbound: "Inbound",
  available: "Available",
  short: "Short",
}

export const COVERAGE_TONE: Record<PartCheck["coverage"], "ok" | "info" | "warn" | "danger" | "default"> = {
  issued: "default",
  reserved: "ok",
  inbound: "info",
  available: "ok",
  short: "danger",
}

export const PAY_LABEL: Record<string, string> = { customer: "Customer pay", warranty: "Warranty", internal: "Internal" }

export const LANG_LABEL: Record<string, string> = { en: "English", es: "Spanish", hi: "Hindi" }
