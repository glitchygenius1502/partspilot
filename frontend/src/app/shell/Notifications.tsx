import {
  BellIcon,
  ChatCircleTextIcon,
  InfoIcon,
  LightningIcon,
  PackageIcon,
  SealCheckIcon,
  TruckIcon,
  WarningOctagonIcon,
  type Icon,
} from "@phosphor-icons/react"
import { useState } from "react"
import { useNavigate } from "react-router"

import { EmptyState } from "@/components/common/EmptyState"
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover"
import type { Notification } from "@/lib/api/types"
import { useMarkRead, useNotifications, useOwnStore } from "@/lib/governance"
import { fmtClock } from "@/lib/time"
import { useAgentsPanel } from "@/lib/agents"
import { useUi } from "@/lib/ui"
import { cn } from "@/lib/utils"

const KIND: Record<Notification["kind"], { icon: Icon; tone: string }> = {
  approval_needed: { icon: SealCheckIcon, tone: "text-warn" },
  auto_action: { icon: LightningIcon, tone: "text-brand-ink" },
  transfer: { icon: TruckIcon, tone: "text-info" },
  arrival: { icon: PackageIcon, tone: "text-ok" },
  stall: { icon: WarningOctagonIcon, tone: "text-danger" },
  customer: { icon: ChatCircleTextIcon, tone: "text-info" },
  info: { icon: InfoIcon, tone: "text-fg-3" },
}

export function Notifications() {
  const { storeId, staff } = useOwnStore()
  const { data: items } = useNotifications(storeId, staff)
  const markRead = useMarkRead(storeId)
  const navigate = useNavigate()
  const setViewStore = useUi((s) => s.setViewStore)
  const [open, setOpen] = useState(false)
  if (!staff) return null
  const unread = (items ?? []).filter((n) => !n.read).length

  const go = (n: Notification) => {
    if (!n.read) markRead.mutate({ ids: [n.id] })
    setOpen(false)
    // Every notice leads somewhere: a store-to-store request to the Parts Desk, an agent's own
    // move to the Agents panel, anything about a job to that job.
    if (n.kind === "transfer" && !n.ro_id) {
      setViewStore(n.store_id)
      navigate("/app/parts-desk")
    } else if (n.ro_id) {
      setViewStore(n.store_id)
      navigate(`/app/control-tower?ro=${n.ro_id}`)
    } else if (n.kind === "auto_action") {
      useAgentsPanel.getState().setOpen(true)
    } else {
      navigate("/app/audit")
    }
  }

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger
        aria-label={unread ? `Notifications, ${unread} unread` : "Notifications"}
        className="relative grid size-8 place-items-center rounded-md text-fg-3 transition-colors hover:bg-surface-2 hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
      >
        <BellIcon className="size-[18px]" weight={unread ? "fill" : "regular"} />
        {unread > 0 && (
          <span className="absolute top-0.5 right-0.5 grid min-w-4 place-items-center rounded-full bg-warn px-1 font-mono text-[0.625rem] leading-4 font-semibold text-background tabular">
            {unread > 9 ? "9+" : unread}
          </span>
        )}
      </PopoverTrigger>
      <PopoverContent align="end" className="w-[380px] p-0">
        <div className="flex items-center justify-between border-b border-border px-3.5 py-2.5">
          <span className="text-sm font-medium text-foreground">Notifications</span>
          <button
            type="button"
            disabled={!unread}
            onClick={() => markRead.mutate({ all: true })}
            className="text-xs text-fg-3 hover:text-foreground disabled:opacity-40"
          >
            Mark all read
          </button>
        </div>
        {(items ?? []).length === 0 ? (
          <EmptyState icon={<BellIcon />} title="All quiet" className="py-8">
            Approvals, automatic actions and customer replies show up here.
          </EmptyState>
        ) : (
          <ul className="max-h-[420px] divide-y divide-border overflow-auto">
            {(items ?? []).slice(0, 40).map((n) => {
              const meta = KIND[n.kind]
              const IconC = meta.icon
              return (
                <li key={n.id}>
                  <button
                    type="button"
                    onClick={() => go(n)}
                    className={cn("flex w-full gap-2.5 px-3.5 py-2.5 text-left transition-colors hover:bg-surface-2", !n.read && "bg-brand-soft/30")}
                  >
                    <IconC weight="fill" className={cn("mt-0.5 size-4 shrink-0", meta.tone)} />
                    <span className="min-w-0 flex-1">
                      <span className="block text-xs leading-snug text-foreground">{n.title}</span>
                      {n.body && <span className="mt-0.5 line-clamp-2 block text-2xs text-fg-3">{n.body}</span>}
                    </span>
                    <span className="shrink-0 font-mono text-2xs text-fg-3 tabular">{fmtClock(n.t)}</span>
                  </button>
                </li>
              )
            })}
          </ul>
        )}
      </PopoverContent>
    </Popover>
  )
}
