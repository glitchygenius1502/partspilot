import { ShieldCheckIcon, TrayIcon } from "@phosphor-icons/react"
import { AnimatePresence, motion } from "motion/react"
import { Link } from "react-router"

import { EmptyState } from "@/components/common/EmptyState"
import { Skeleton } from "@/components/ui/skeleton"
import { useActions, useCanDecide, usePolicy } from "@/lib/governance"

import { ActionCard, ActionRow } from "./ActionCard"
import { TIER_LABEL } from "./labels"

export function ActionInbox({ storeId, onFocusRo }: { storeId: string; onFocusRo?: (roId: string) => void }) {
  const { data: actions, isLoading } = useActions(storeId)
  const { data: policy } = usePolicy(storeId)
  const canDecide = useCanDecide()
  const pending = (actions ?? []).filter((a) => a.status === "pending_approval")
  const recent = (actions ?? []).filter((a) => a.status !== "pending_approval" && a.status !== "proposed").slice(0, 25)
  const tier = policy?.policy.tier

  return (
    <section className="flex min-h-0 flex-1 flex-col" aria-label="Action inbox" data-focus-scope>
      <div className="min-h-0 flex-1 overflow-auto">
        {tier && (
          <Link
            to="/app/policies"
            className="flex items-center gap-2 border-b border-border px-4 py-2 text-2xs text-fg-3 transition-colors hover:bg-surface-2 hover:text-fg-2"
          >
            <ShieldCheckIcon className="size-3.5" />
            <span>
              <span className="font-medium text-fg-2">{TIER_LABEL[tier]} mode.</span>{" "}
              {policy?.tiers.find((t) => t.tier === tier)?.summary}
            </span>
          </Link>
        )}
        {isLoading && (
          <div className="space-y-3 p-4">
            <Skeleton className="h-36 w-full" />
            <Skeleton className="h-36 w-full" />
          </div>
        )}
        {!isLoading && pending.length === 0 && (
          <EmptyState icon={<TrayIcon />} title="Nothing waiting on you" className="py-10">
            {tier === "advise"
              ? "This store is in Advise mode: PartsPilot flags risks on the board but drafts nothing."
              : "When a part is short, PartsPilot drafts the transfer, order or customer text here for one-click approval."}
          </EmptyState>
        )}
        {pending.length > 0 && (
          <div className="space-y-3 p-4">
            <AnimatePresence initial={false}>
              {pending.map((a) => (
                <motion.div key={a.id} layout initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, height: 0 }} transition={{ duration: 0.18 }}>
                  <ActionCard action={a} canDecide={canDecide(a)} onFocusRo={onFocusRo} />
                </motion.div>
              ))}
            </AnimatePresence>
          </div>
        )}
        {recent.length > 0 && (
          <>
            <h3
              tabIndex={-1}
              data-focus-fallback
              className="sticky top-0 z-10 border-y border-border bg-surface px-4 py-1.5 text-2xs font-medium tracking-wide text-fg-3 uppercase outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              Recent decisions
            </h3>
            <ul className="divide-y divide-border">
              {recent.map((a) => (
                <ActionRow key={a.id} action={a} canUndo={canDecide(a)} onFocusRo={onFocusRo} />
              ))}
            </ul>
          </>
        )}
      </div>
    </section>
  )
}
