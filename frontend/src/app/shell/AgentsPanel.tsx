import { ArrowRightIcon, CalendarCheckIcon, ChatsCircleIcon, EyeIcon, HandshakeIcon, PackageIcon, ShieldCheckIcon, StackIcon } from "@phosphor-icons/react"
import { useNavigate } from "react-router"

import { AiMark } from "@/components/brand/AiMark"
import { StatusDot, type Tone } from "@/components/common/StatusDot"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { Skeleton } from "@/components/ui/skeleton"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { ActionRow } from "@/features/governance/ActionCard"
import { TIER_LABEL } from "@/features/governance/labels"
import type { AgentProfile } from "@/lib/api/types"
import { useAgents, useAgentsPanel, useCanSeeAgents } from "@/lib/agents"
import { useActions, useCanDecide } from "@/lib/governance"
import { useStores } from "@/lib/queries"
import { fmtClock } from "@/lib/time"
import { useViewStoreId } from "@/lib/ui"
import { cn } from "@/lib/utils"

const ICON: Record<AgentProfile["id"], typeof PackageIcon> = {
  parts: PackageIcon,
  dispatcher: CalendarCheckIcon,
  comms: ChatsCircleIcon,
  count: StackIcon,
  stores: HandshakeIcon,
}

const STATE_TONE: Record<AgentProfile["state"], Tone> = {
  watching: "ok",
  working: "brand",
  paused: "warn",
  suggesting: "info",
  off: "neutral",
}

/** The top-bar button: the agents at a glance, with a dot when one is waiting on you. */
export function AgentsButton() {
  const canSee = useCanSeeAgents()
  const storeId = useViewStoreId()
  const setOpen = useAgentsPanel((s) => s.setOpen)
  const { data } = useAgents(storeId, canSee)
  if (!canSee) return null
  const waiting = (data?.agents ?? []).reduce((n, a) => n + a.waiting, 0)
  const working = (data?.agents ?? []).some((a) => a.state === "working")
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Button data-tour="agents" variant="ghost" size="sm" className="relative shrink-0 gap-1.5 text-fg-2" onClick={() => setOpen(true)} aria-label={`Agents${waiting ? `, ${waiting} waiting on you` : ""}`}>
          <AiMark className="size-3.5" active={working} />
          <span className="hidden @[880px]:inline">Agents</span>
          {waiting > 0 && <span className="ml-0.5 rounded-full bg-warn px-1.5 font-mono text-2xs leading-4 text-black tabular">{waiting}</span>}
        </Button>
      </TooltipTrigger>
      <TooltipContent>What PartsPilot's agents are doing, and what they may do</TooltipContent>
    </Tooltip>
  )
}

function AgentSection({ agent, storeName }: { agent: AgentProfile; storeName: string }) {
  const Icon = ICON[agent.id]
  const storeId = useViewStoreId()
  const { data: actions } = useActions(storeId)
  const canDecide = useCanDecide()
  const byId = new Map((actions ?? []).map((a) => [a.id, a]))
  return (
    <section className="border-b border-border px-5 py-4 last:border-b-0" aria-labelledby={`agent-${agent.id}`}>
      <header className="flex items-center gap-2.5">
        <span className="ring-ai flex size-8 shrink-0 items-center justify-center rounded-md">
          <Icon className="size-4 text-foreground" />
        </span>
        <div className="min-w-0 flex-1">
          <h3 id={`agent-${agent.id}`} className="text-sm font-medium text-foreground">
            {agent.name}
          </h3>
          <p className="flex items-center gap-1.5 text-2xs text-fg-3">
            <StatusDot tone={STATE_TONE[agent.state]} pulse={agent.state === "working"} />
            {agent.state_label}
            <span className="text-fg-4">·</span>
            <span className="font-mono tabular">{agent.done}</span> done today
            {agent.waiting > 0 && (
              <>
                <span className="text-fg-4">·</span>
                <span className="text-warn">{agent.waiting} waiting on you</span>
              </>
            )}
          </p>
        </div>
      </header>
      <p className="mt-2 text-xs leading-relaxed text-fg-2">{agent.does}</p>
      <dl className="mt-2.5 space-y-1.5 text-xs">
        <div className="flex gap-2">
          <dt className="flex w-20 shrink-0 items-center gap-1 text-fg-3">
            <EyeIcon className="size-3.5" /> Watches
          </dt>
          <dd className="min-w-0 text-fg-2">{agent.watches}</dd>
        </div>
        <div className="flex gap-2">
          <dt className="flex w-20 shrink-0 items-center gap-1 text-fg-3">
            <ShieldCheckIcon className="size-3.5" /> Can
          </dt>
          <dd className="min-w-0 text-fg-2">
            {agent.may} <span className="text-fg-3">({storeName}'s policy)</span>
          </dd>
        </div>
      </dl>
      {agent.last_look && <p className="mt-2 text-2xs text-fg-3">{agent.last_look}</p>}
      {agent.recent.length > 0 && (
        <ul className="mt-2 divide-y divide-border rounded-md border border-border bg-surface">
          {agent.recent.map((r, i) => {
            const action = r.action_id ? byId.get(r.action_id) : undefined
            if (action)
              return (
                <ActionRow key={r.action_id} action={action} canUndo={canDecide(action)} compact={false} />
              )
            return (
              <li key={`${r.t}-${i}`} className="flex gap-2.5 px-4 py-2.5">
                <span className="mt-px shrink-0 font-mono text-2xs text-fg-3 tabular">{fmtClock(r.t)}</span>
                <div className="min-w-0 flex-1">
                  <p className="text-xs leading-snug text-foreground">{r.summary}</p>
                  {r.reason && <p className="truncate text-2xs text-fg-3">{r.reason}</p>}
                </div>
                <Badge className="shrink-0 self-start">{r.status}</Badge>
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}

export function AgentsPanel() {
  const canSee = useCanSeeAgents()
  const open = useAgentsPanel((s) => s.open)
  const setOpen = useAgentsPanel((s) => s.setOpen)
  const storeId = useViewStoreId()
  const { data: stores } = useStores()
  const { data, isLoading } = useAgents(storeId, canSee && open, open)
  const navigate = useNavigate()
  if (!canSee) return null
  const storeName = stores?.find((s) => s.id === storeId)?.short_name ?? "This store"
  return (
    <Sheet open={open} onOpenChange={setOpen}>
      <SheetContent side="right" className="flex w-full flex-col gap-0 p-0 sm:max-w-lg">
        <SheetHeader className="border-b border-border px-5 py-4">
          <SheetTitle className="flex items-center gap-2">
            <AiMark className="size-5" /> Agents · {storeName}
          </SheetTitle>
          <SheetDescription>
            Each agent acts only through {storeName}'s policy. Every action is explained, audited and, where it can be, undoable.
          </SheetDescription>
        </SheetHeader>
        <div className={cn("min-h-0 flex-1 overflow-y-auto", isLoading && "space-y-3 p-5")}>
          {isLoading
            ? Array.from({ length: 4 }, (_, i) => <Skeleton key={i} className="h-28 w-full" />)
            : data?.agents.map((a) => <AgentSection key={a.id} agent={a} storeName={storeName} />)}
        </div>
        <div className="flex items-center justify-between border-t border-border px-5 py-3 text-xs text-fg-3">
          <span>Autonomy: {data ? TIER_LABEL[data.tier] : "…"} mode</span>
          <Button
            size="sm"
            variant="ghost"
            onClick={() => {
              setOpen(false)
              navigate("/app/policies")
            }}
          >
            Change the guardrails <ArrowRightIcon />
          </Button>
        </div>
      </SheetContent>
    </Sheet>
  )
}
