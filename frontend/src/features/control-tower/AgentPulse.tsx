import { CaretRightIcon } from "@phosphor-icons/react"
import { AnimatePresence, motion } from "motion/react"
import { useEffect, useMemo } from "react"

import { useAgents, useAgentsPanel, useCanSeeAgents } from "@/lib/agents"
import { fmtClock } from "@/lib/time"
import { cn } from "@/lib/utils"

const DONE: Record<string, string> = {
  executed: "did",
  pending_approval: "drafted for you",
  rejected: "had this rejected",
  undone: "had this undone",
  failed: "couldn't do",
}

const DOT: Record<string, string> = {
  working: "bg-ai-2",
  watching: "bg-brand",
  suggesting: "bg-info",
  paused: "bg-warn",
  off: "bg-fg-4/50",
}

/**
 * The agents, present on the screen: one dot each (it pulses while that agent works) and the latest
 * thing any of them did, sliding in as it happens. Opens the Agents panel. Refreshes whenever the
 * shop changes, rather than on a timer.
 */
export function AgentPulse({ storeId, changed }: { storeId: string; changed: unknown }) {
  const canSee = useCanSeeAgents()
  const { data, refetch } = useAgents(storeId, canSee)
  const open = useAgentsPanel((s) => s.setOpen)
  useEffect(() => {
    if (!canSee) return
    const t = window.setTimeout(() => void refetch(), 450)
    return () => window.clearTimeout(t)
  }, [changed, canSee, refetch])
  const latest = useMemo(() => {
    const all = (data?.agents ?? []).flatMap((a) => a.recent.filter((r) => DONE[r.status]).map((r) => ({ ...r, agent: a.name })))
    return all.sort((a, b) => b.t - a.t)[0]
  }, [data])
  if (!canSee || !data) return null
  const working = data.agents.filter((a) => a.state === "working").length
  return (
    <button
      type="button"
      onClick={() => open(true)}
      className="group ml-auto hidden min-w-0 shrink items-center gap-3 border-l border-border px-5 text-left transition-colors hover:bg-surface-2/50 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none xl:flex"
      aria-label={`Latest agent activity: ${data.agents.length} on duty${working ? `, ${working} working now` : ""}. Opens the Agents panel.`}
    >
      <span className="flex shrink-0 items-center gap-1" aria-hidden="true">
        {data.agents.map((a) => (
          <span key={a.id} className="relative flex size-2" title={`${a.name}: ${a.state_label}`}>
            {a.state === "working" && <span className="absolute inline-flex size-full rounded-full bg-ai-2 opacity-70 motion-safe:animate-ping" />}
            <span className={cn("relative inline-flex size-2 rounded-full", DOT[a.state] ?? DOT.watching)} />
          </span>
        ))}
      </span>
      <span className="relative min-w-0 overflow-hidden" aria-live="polite">
        <AnimatePresence mode="popLayout" initial={false}>
          <motion.span
            key={latest ? `${latest.agent}-${latest.t}-${latest.summary}` : "none"}
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -10 }}
            transition={{ duration: 0.3, ease: [0.16, 1, 0.3, 1] }}
            className="block truncate text-xs"
          >
            {latest ? (
              <>
                <span className="font-medium text-foreground">{latest.agent}</span>
                <span className="text-fg-3"> {DONE[latest.status]} · </span>
                <span className="text-fg-2">{latest.summary}</span>
                <span className="font-mono text-fg-3 tabular"> · {fmtClock(latest.t)}</span>
              </>
            ) : (
              <span className="text-fg-3">
                {data.agents.length} agents watching this store. Nothing needed doing yet.
              </span>
            )}
          </motion.span>
        </AnimatePresence>
      </span>
      <CaretRightIcon className="size-3.5 shrink-0 text-fg-3 transition-transform group-hover:translate-x-0.5" aria-hidden="true" />
    </button>
  )
}
