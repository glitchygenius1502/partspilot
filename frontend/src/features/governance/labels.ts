import {
  CalendarCheckIcon,
  ChatCircleTextIcon,
  HandshakeIcon,
  ListChecksIcon,
  ShoppingCartIcon,
  type Icon,
} from "@phosphor-icons/react"

import type { Tone } from "@/components/common/StatusDot"
import type { ActionStatus, ActionType, AutonomyTier, PolicyMode } from "@/lib/api/types"

export const ACTION_TYPE: Record<ActionType, { label: string; plural: string; icon: Icon }> = {
  transfer_request: { label: "Store transfer", plural: "Store transfers", icon: HandshakeIcon },
  vendor_po: { label: "Vendor order", plural: "Vendor orders", icon: ShoppingCartIcon },
  schedule_commit: { label: "Schedule change", plural: "Re-plans", icon: CalendarCheckIcon },
  customer_msg: { label: "Customer text", plural: "Customer texts", icon: ChatCircleTextIcon },
  verify_pick: { label: "Shelf count", plural: "Shelf counts", icon: ListChecksIcon },
}

export const ACTION_STATUS: Record<ActionStatus, { label: string; tone: Tone }> = {
  proposed: { label: "Proposed", tone: "info" },
  pending_approval: { label: "Needs approval", tone: "warn" },
  approved: { label: "Approved", tone: "info" },
  executed: { label: "Done", tone: "ok" },
  rejected: { label: "Rejected", tone: "neutral" },
  blocked: { label: "Blocked", tone: "danger" },
  undone: { label: "Undone", tone: "neutral" },
  expired: { label: "No longer needed", tone: "neutral" },
  failed: { label: "Couldn't run", tone: "danger" },
}

export const STATUS_BADGE: Record<Tone, "default" | "ok" | "warn" | "danger" | "info" | "brand"> = {
  neutral: "default",
  ok: "ok",
  warn: "warn",
  danger: "danger",
  info: "info",
  brand: "brand",
}

export const TIER_LABEL: Record<AutonomyTier, string> = { advise: "Advise", assist: "Assist", auto: "Auto" }

export const MODE_LABEL: Record<PolicyMode, string> = { auto: "Runs on its own", approve: "Needs approval", block: "Never" }

export const LANG_NAME: Record<string, string> = { en: "English", es: "Spanish", hi: "Hindi" }
