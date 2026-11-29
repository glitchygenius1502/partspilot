import {
  BrainIcon,
  ChartLineUpIcon,
  FingerprintIcon,
  MapTrifoldIcon,
  PackageIcon,
  ShieldCheckIcon,
  SquaresFourIcon,
  type Icon,
} from "@phosphor-icons/react"

import type { Role } from "@/lib/api/types"

export interface NavItem {
  to: string
  label: string
  icon: Icon
  hint: string
  keys: string
}

export const NAV: NavItem[] = [
  { to: "/app/control-tower", label: "Control Tower", icon: SquaresFourIcon, hint: "Bays, risks and approvals", keys: "G T" },
  { to: "/app/parts-desk", label: "Parts Desk", icon: PackageIcon, hint: "Transfers, picks and stocking", keys: "G P" },
  { to: "/app/network", label: "Network", icon: MapTrifoldIcon, hint: "Stores and live transfers", keys: "G N" },
  { to: "/app/impact", label: "Impact", icon: ChartLineUpIcon, hint: "Recovered hours and dollars", keys: "G I" },
  { to: "/app/insights", label: "Insights", icon: BrainIcon, hint: "What the history teaches", keys: "G L" },
  { to: "/app/policies", label: "Policies", icon: ShieldCheckIcon, hint: "Autonomy and guardrails", keys: "G O" },
  { to: "/app/audit", label: "Audit", icon: FingerprintIcon, hint: "Every action, explained", keys: "G A" },
]

/** Where each seat lands after picking a persona. */
export function homeFor(role: Role, roId?: string): string {
  switch (role) {
    case "parts_manager":
      return "/app/parts-desk"
    case "technician":
      return "/tech"
    case "customer":
      return roId ? `/status/${roId}` : "/status"
    default:
      return "/app/control-tower"
  }
}
