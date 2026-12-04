import {
  ArrowsClockwiseIcon,
  CalendarBlankIcon,
  FactoryIcon,
  GlobeHemisphereWestIcon,
  LightningIcon,
  MopedIcon,
  PackageIcon,
  SirenIcon,
  StorefrontIcon,
  TruckIcon,
  VanIcon,
  type Icon,
} from "@phosphor-icons/react"

import type { SourceOption } from "@/lib/api/types"

export const KIND_ICON: Record<SourceOption["kind"], Icon> = {
  own_shelf: PackageIcon,
  own_inbound: PackageIcon,
  sister_store: StorefrontIcon,
  network_store: GlobeHemisphereWestIcon,
  vendor: TruckIcon,
  oem: FactoryIcon,
}

export const METHOD: Record<SourceOption["method"], { label: string; icon: Icon }> = {
  superseded: { label: "Superseded stock", icon: ArrowsClockwiseIcon },
  shuttle: { label: "Group shuttle", icon: VanIcon },
  hot_shot: { label: "Hot-shot", icon: LightningIcon },
  courier: { label: "Courier", icon: MopedIcon },
  delivery_run: { label: "Delivery run", icon: TruckIcon },
  emergency: { label: "Emergency order", icon: SirenIcon },
  stock_order: { label: "Stock order", icon: CalendarBlankIcon },
}

export const PART_TYPE_LABEL: Record<string, string> = { oem: "OEM", aftermarket: "Aftermarket", reman: "Reman" }

export function actionLabel(o: SourceOption): string {
  if (o.method === "superseded") return "Use"
  if (o.needs_consent) return "Customer OK'd: order"
  if (o.kind === "sister_store" || o.kind === "network_store") return "Request"
  return "Order"
}
