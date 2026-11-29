import {
  BrainIcon,
  CarIcon,
  ChartLineUpIcon,
  FingerprintIcon,
  MapTrifoldIcon,
  PackageIcon,
  ShieldCheckIcon,
  SquaresFourIcon,
  type Icon,
} from "@phosphor-icons/react"

import type { Role } from "@/lib/api/types"

export type NavGroup = "Operate" | "Network" | "Learn" | "Govern"

export interface NavItem {
  to: string
  label: string
  icon: Icon
  hint: string
  keys: string // "G T": press G, then T
  group: NavGroup
}

export const NAV: NavItem[] = [
  { to: "/app/control-tower", label: "Control Tower", icon: SquaresFourIcon, hint: "Bays, risks and approvals", keys: "G T", group: "Operate" },
  { to: "/app/parts-desk", label: "Parts Desk", icon: PackageIcon, hint: "Transfers, picks and stocking", keys: "G P", group: "Operate" },
  { to: "/app/lot", label: "Lot", icon: CarIcon, hint: "Inventory, lot walk and recon", keys: "G L", group: "Operate" },
  { to: "/app/network", label: "Network", icon: MapTrifoldIcon, hint: "Stores, stock and live transfers", keys: "G N", group: "Network" },
  { to: "/app/impact", label: "Impact", icon: ChartLineUpIcon, hint: "Recovered hours and dollars", keys: "G I", group: "Learn" },
  { to: "/app/insights", label: "Insights", icon: BrainIcon, hint: "What the history teaches", keys: "G S", group: "Learn" },
  { to: "/app/policies", label: "Policies", icon: ShieldCheckIcon, hint: "Autonomy and guardrails", keys: "G O", group: "Govern" },
  { to: "/app/audit", label: "Audit", icon: FingerprintIcon, hint: "Every action, explained", keys: "G A", group: "Govern" },
]

export const NAV_GROUPS: NavGroup[] = ["Operate", "Network", "Learn", "Govern"]

/** Where each seat lands after picking a persona. */
export function homeFor(role: Role, roId?: string): string {
  switch (role) {
    case "parts_manager":
      return "/app/parts-desk"
    case "technician":
      return "/tech"
    case "lot_associate":
      return "/lot"
    case "customer":
      return roId ? `/status/${roId}` : "/status"
    default:
      return "/app/control-tower"
  }
}
