import { HandshakeIcon, SealCheckIcon, UserIcon } from "@phosphor-icons/react"

import { AiMark } from "@/components/brand/AiMark"
import { Badge } from "@/components/ui/badge"
import type { TransferRequest } from "@/lib/api/types"
import { fmtClock } from "@/lib/time"
import { cn } from "@/lib/utils"

const STATUS: Record<TransferRequest["status"], { label: string; variant: "info" | "ok" | "warn" | "danger" | "default" | "brand" }> = {
  requested: { label: "Requested", variant: "default" },
  pending_approval: { label: "Awaiting approval", variant: "warn" },
  approved: { label: "Approved", variant: "brand" },
  dispatched: { label: "On the way", variant: "info" },
  arrived: { label: "Arrived", variant: "ok" },
  declined: { label: "Declined", variant: "danger" },
  cancelled: { label: "Cancelled", variant: "default" },
}

const METHOD_LABEL = { shuttle: "group shuttle", hot_shot: "hot-shot", courier: "courier" } as const

/** The two stores' agents (and the humans who approve) talking it out. */
export function AgentConversation({ xfer, storeNames, viewerStore }: { xfer: TransferRequest; storeNames: Record<string, string>; viewerStore: string }) {
  const st = STATUS[xfer.status]
  const from = storeNames[xfer.from_store] ?? xfer.from_store
  const to = storeNames[xfer.to_store] ?? xfer.to_store
  return (
    <div className="rounded-md border border-border">
      <div className="flex items-start gap-2 border-b border-border px-3 py-2">
        <HandshakeIcon className="mt-0.5 size-4 shrink-0 text-fg-3" />
        <div className="min-w-0 flex-1">
          <div className="text-xs font-medium whitespace-nowrap text-foreground">
            {to} ↔ {from}
          </div>
          <div className="truncate text-2xs text-fg-3">
            {xfer.qty || xfer.qty_requested} × <span className="font-mono">{xfer.part_no}</span> · {METHOD_LABEL[xfer.method]}
          </div>
        </div>
        <Badge variant={st.variant} className="shrink-0">
          {st.label}
        </Badge>
      </div>
      <ol className="space-y-2 px-3 py-3">
        {xfer.messages.map((m, i) => {
          if (m.actor === "system") {
            return (
              <li key={i} className="flex items-start justify-center gap-1.5 px-6 text-center text-2xs text-fg-3">
                <SealCheckIcon className="mt-px size-3 shrink-0" />
                {m.text}
              </li>
            )
          }
          const mine = m.store_id === viewerStore
          return (
            <li key={i} className={cn("flex gap-2", mine ? "flex-row-reverse" : "flex-row")}>
              <span
                className={cn(
                  "mt-0.5 grid size-5 shrink-0 place-items-center rounded-full",
                  m.actor === "human" ? "bg-surface-3 text-fg-2" : "bg-surface-2"
                )}
              >
                {m.actor === "human" ? <UserIcon className="size-3" /> : <AiMark className="size-3" />}
              </span>
              <div className={cn("max-w-[85%]", mine && "text-right")}>
                <div className="text-2xs text-fg-3">
                  {m.author} · <span className="font-mono tabular">{fmtClock(m.t)}</span>
                </div>
                <div
                  className={cn(
                    "mt-0.5 inline-block rounded-lg px-2.5 py-1.5 text-left text-xs leading-snug",
                    mine ? "bg-brand-soft text-foreground" : "bg-surface-2 text-fg-2",
                    m.actor === "human" && "border border-border-strong bg-surface"
                  )}
                >
                  {m.text}
                </div>
              </div>
            </li>
          )
        })}
      </ol>
      {(xfer.status === "approved" || xfer.status === "dispatched") && (
        <div className="border-t border-border px-3 py-2 text-2xs text-fg-3">
          Leaves {from} {fmtClock(xfer.dispatch_at)} · arrives by <span className="font-mono text-fg-2">{fmtClock(xfer.ready_p80)}</span>
        </div>
      )}
    </div>
  )
}
