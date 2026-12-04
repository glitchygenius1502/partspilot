import { CarProfileIcon, ClockCountdownIcon, CurrencyDollarIcon, HourglassMediumIcon, StackIcon, WarningIcon } from "@phosphor-icons/react"
import { AnimatePresence, motion } from "motion/react"
import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import { useSearchParams } from "react-router"

import { toast } from "sonner"

import { AiMark } from "@/components/brand/AiMark"
import { PageHeader } from "@/components/common/PageHeader"
import { Button } from "@/components/ui/button"
import { ActionInbox } from "@/features/governance/ActionInbox"
import { WalkInSheet } from "@/features/intake/WalkInSheet"
import { Planning, PlanPanel } from "@/features/plan/PlanPanel"
import { useActions } from "@/lib/governance"
import { useAgent } from "@/lib/agent"
import { useVoice } from "@/lib/voice"
import { api, ApiError } from "@/lib/api/client"
import { useApplyPlan, useDiscardPlan, useProposePlan } from "@/lib/plan"
import { useSession } from "@/lib/session"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import type { Assignment, Plan, RepairOrder, RiskItem, Technician } from "@/lib/api/types"
import { useBoard } from "@/lib/shop"
import { fmtClock, usd } from "@/lib/time"
import { useUi, useViewStoreId } from "@/lib/ui"
import { usePrefs, type Zoom } from "@/lib/prefs"
import { QueryError } from "@/components/common/QueryError"
import { Stat } from "@/components/common/Stat"
import { cn, isTypingTarget } from "@/lib/utils"

import { BayBoard } from "./BayBoard"
import { AgentPulse } from "./AgentPulse"
import { MomentsMenu } from "./MomentsMenu"
import { Radar } from "./Radar"
import { RoPanel } from "./RoPanel"
import { TechRoster } from "./TechRoster"
import { bayGaps, DAY_START, idleHours } from "./timeline"

const ZOOM_PX: Record<Zoom, number | null> = { fit: null, hour: 132, half: 220 }

function Legend() {
  const item = (swatch: string, label: string) => (
    <span className="flex items-center gap-1.5">
      <span className={cn("h-2.5 w-4 rounded-xs border", swatch)} />
      {label}
    </span>
  )
  return (
    <div className="hidden items-center gap-4 text-2xs whitespace-nowrap text-fg-3 xl:flex">
      {item("border-border-strong bg-surface-3", "Scheduled")}
      {item("border-brand/50 bg-brand-soft", "In progress")}
      {item("border-danger/60 bg-[repeating-linear-gradient(135deg,var(--danger-soft)_0_3px,transparent_3px_6px)]", "Waiting on parts")}
      {item("border-dashed border-fg-4/50 bg-transparent", "Idle")}
      {item("border-border bg-surface-2", "Done")}
    </div>
  )
}

type AsideTab = "inbox" | "techs"

function AsideTabs({ tab, onTab, waiting }: { tab: AsideTab; onTab: (t: AsideTab) => void; waiting: number }) {
  const item = (id: AsideTab, label: string, count?: number) => (
    <button
      type="button"
      role="tab"
      id={`aside-tab-${id}`}
      aria-selected={tab === id}
      aria-controls="aside-panel"
      tabIndex={tab === id ? 0 : -1}
      onClick={() => onTab(id)}
      onKeyDown={(e) => {
        if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
          e.preventDefault()
          const next: AsideTab = id === "inbox" ? "techs" : "inbox"
          onTab(next)
          document.getElementById(`aside-tab-${next}`)?.focus()
        }
      }}
      className={cn(
        "relative flex h-9 items-center gap-1.5 px-1 text-2xs font-medium tracking-wide uppercase transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
        tab === id ? "text-foreground" : "text-fg-3 hover:text-fg-2"
      )}
    >
      {label}
      {count ? (
        <span className="grid min-w-4 place-items-center rounded-full bg-warn px-1 font-mono text-[0.625rem] leading-4 font-semibold text-background tabular">
          {count}
        </span>
      ) : null}
      {tab === id && <motion.span layoutId="aside-tab" className="absolute inset-x-0 -bottom-px h-0.5 rounded-full bg-brand" />}
    </button>
  )
  return (
    <div role="tablist" aria-label="Side panel" className="flex shrink-0 items-center gap-4 border-b border-border px-4">
      {item("inbox", "Inbox", waiting)}
      {item("techs", "Technicians")}
    </div>
  )
}

function FlexTray({ ros, onSelect }: { ros: RepairOrder[]; onSelect: (id: string) => void }) {
  if (ros.length === 0) return null
  return (
    <div className="flex items-center gap-3 border-t border-border bg-surface px-4 py-2.5">
      <span className="flex shrink-0 items-center gap-1.5 text-2xs font-medium tracking-wide text-fg-3 uppercase">
        <StackIcon className="size-3.5" /> Flex backlog
      </span>
      <div className="flex min-w-0 flex-1 gap-1.5 overflow-x-auto">
        {ros.map((ro) => (
          <button
            key={ro.id}
            type="button"
            onClick={() => onSelect(ro.id)}
            className="flex shrink-0 items-center gap-2 rounded-md border border-dashed border-border-strong bg-background px-2 py-1 text-xs hover:border-brand/60 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
          >
            <span className="font-mono font-medium tabular">{ro.number}</span>
            <span className="text-fg-3">{ro.lines[0]?.op_code === "PDI" ? "PDI" : "Recon"}</span>
            <span className="text-fg-2">{ro.vehicle_label}</span>
            <span className="font-mono text-fg-3 tabular">{ro.lines.reduce((h, l) => h + l.flat_rate_hours, 0).toFixed(1)}h</span>
          </button>
        ))}
      </div>
      <span className="shrink-0 text-2xs text-fg-3">Internal work that can fill idle time</span>
    </div>
  )
}

export function ControlTowerPage() {
  const storeId = useViewStoreId()
  const setViewStore = useUi((s) => s.setViewStore)
  const zoom = usePrefs((p) => p.zoom)
  const setZoom = usePrefs((p) => p.setZoom)
  const scroller = useRef<HTMLDivElement>(null)
  const { data: board, isLoading, isError: boardFailed, error: boardError, refetch: refetchBoard } = useBoard(storeId)
  const [params, setParams] = useSearchParams()
  const selectedId = params.get("ro")

  const select = useCallback(
    (id: string) =>
      setParams(
        (p) => {
          if (p.get("ro") === id) p.delete("ro")
          else p.set("ro", id)
          return p
        },
        { replace: true }
      ),
    [setParams]
  )
  const close = useCallback(
    () =>
      setParams(
        (p) => {
          p.delete("ro")
          return p
        },
        { replace: true }
      ),
    [setParams]
  )

  const persona = useSession((s) => s.persona)
  const canPlan = !!persona && persona.store_id === storeId && ["service_manager", "advisor"].includes(persona.role)
  const walkInOpen = canPlan && params.get("walkin") === "1"
  const setWalkIn = useCallback(
    (on: boolean) =>
      setParams(
        (p) => {
          if (on) p.set("walkin", "1")
          else p.delete("walkin")
          return p
        },
        { replace: true }
      ),
    [setParams]
  )
  const hasInbox = !!persona && persona.store_id === storeId && ["service_manager", "advisor", "parts_manager"].includes(persona.role)
  const { data: actions } = useActions(storeId, hasInbox)
  const waiting = (actions ?? []).filter((a) => a.status === "pending_approval").length
  const [tabState, setTabState] = useState<AsideTab>("inbox")
  const wantedTab = params.get("tab")
  const tab: AsideTab = wantedTab === "inbox" || wantedTab === "techs" ? wantedTab : tabState
  const setTab = (t: AsideTab) => {
    setTabState(t)
    if (wantedTab)
      setParams(
        (p) => {
          p.delete("tab")
          return p
        },
        { replace: true }
      )
  }
  const [proposalState, setProposal] = useState<Plan | null>(null)
  // A plan confirmed by voice leaves review the moment it's applied.
  const appliedByVoice = useVoice((s) => (proposalState ? s.decided[proposalState.id]?.outcome === "done" : false))
  const proposal = proposalState?.store_id === storeId && !appliedByVoice ? proposalState : null
  const [pinNote, setPinNote] = useState<string | null>(null)
  // A plan PartsPilot proposed in chat opens here, exactly like one from the Re-plan button.
  const planToOpen = useAgent((s) => s.planToOpen)
  useEffect(() => {
    if (!planToOpen) return
    let live = true
    api
      .get<Plan>(`/api/plans/${planToOpen}`)
      .then((plan) => {
        if (!live) return
        if (plan.store_id !== storeId) setViewStore(plan.store_id)
        setProposal(plan)
        setPinNote("PartsPilot proposed this plan in chat.")
      })
      .catch(() => toast.error("That plan is no longer available"))
      .finally(() => useAgent.getState().openPlan(null))
    return () => {
      live = false
    }
  }, [planToOpen, storeId, setViewStore])
  const propose = useProposePlan(storeId)
  const applyPlan = useApplyPlan()
  const discardPlan = useDiscardPlan()

  const baseRos = useMemo(() => board?.repair_orders ?? [], [board])
  const ros = useMemo(() => {
    if (!proposal) return baseRos
    const byRo = new Map(proposal.assignments.map((a) => [a.ro_id, a]))
    return baseRos.map((r) => {
      const a = byRo.get(r.id)
      if (!a) return r
      return r.status === "waiting_on_parts"
        ? { ...r, tech_id: a.tech_id }
        : { ...r, tech_id: a.tech_id, bay_id: a.bay_id, start: a.start, end: a.end }
    })
  }, [baseRos, proposal])
  const ghosts = useMemo<Assignment[]>(
    () =>
      (proposal?.diff ?? [])
        .filter((c) => c.before && c.after && (c.before.start !== c.after.start || c.before.bay_id !== c.after.bay_id))
        .map((c) => c.before!),
    [proposal]
  )
  const highlight = useMemo(() => new Set((proposal?.diff ?? []).map((c) => c.ro_id)), [proposal])

  const runPlan = (pins: Parameters<typeof propose.mutate>[0] = [], note: string | null = null) => {
    setPinNote(note)
    propose.mutate(pins, {
      onSuccess: (plan) => setProposal(plan),
      onError: (e) => {
        setProposal(null)
        toast.error(pins.length ? "That move doesn't work" : "Couldn't re-plan", {
          description: e instanceof ApiError ? e.detail : undefined,
        })
      },
    })
  }
  const approve = () => {
    if (!proposal) return
    applyPlan.mutate(proposal.id, {
      onSuccess: (plan) => {
        setProposal(null)
        toast.success("Plan applied", { description: plan.headline })
      },
      onError: (e) => {
        if (e instanceof ApiError && e.status === 409) {
          toast("The shop changed while you were reviewing. Re-planning…")
          runPlan()
        } else toast.error("Couldn't apply the plan", { description: e instanceof ApiError ? e.detail : undefined })
      },
    })
  }
  const discard = () => {
    if (proposal) discardPlan.mutate(proposal.id)
    setProposal(null)
    setPinNote(null)
  }
  useEffect(() => {
    if (!proposal) return
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && !isTypingTarget(e) && setProposal(null)
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [proposal])
  const onMove = (roId: string, bayId: string, start: number) => {
    const ro = baseRos.find((r) => r.id === roId)
    const bay = board?.bays.find((b) => b.id === bayId)
    runPlan([{ ro_id: roId, bay_id: bayId, start }], `Your move: RO ${ro?.number} to ${bay?.name} at ${fmtClock(start)}. PartsPilot re-planned around it.`)
  }
  const roMap = useMemo(() => new Map(ros.map((r) => [r.id, r])), [ros])
  const riskMap = useMemo(() => new Map<string, RiskItem>((board?.risks ?? []).map((r) => [r.ro_id, r])), [board])
  const techMap = useMemo(() => new Map<string, Technician>((board?.technicians ?? []).map((t) => [t.id, t])), [board])
  const clock = board?.clock ?? 450
  const close_ = board?.store.close_time ?? 1080
  const gaps = useMemo(
    () => (board ? bayGaps(board.bays, ros, board.technicians, clock, close_) : []),
    [board, ros, clock, close_]
  )
  const flex = ros.filter((r) => r.is_flex && r.start == null)
  const pxPerHour = ZOOM_PX[zoom]
  const loaded = !!board

  // Keep "now" in view: a third of the way across when zoomed in (unless a job is open).
  useEffect(() => {
    const el = scroller.current
    if (!el || !loaded || pxPerHour == null || selectedId) return
    const x = 156 + ((clock - DAY_START) / 60) * pxPerHour
    el.scrollTo({ left: Math.max(0, x - el.clientWidth / 3), behavior: "smooth" })
  }, [pxPerHour, loaded, clock, selectedId])
  // An opened job comes into view, with when its part is needed and when it can be ready.
  useEffect(() => {
    const el = scroller.current
    const ro = selectedId ? board?.repair_orders.find((r) => r.id === selectedId) : undefined
    if (!el || !ro || ro.start == null || ro.end == null || pxPerHour == null) return
    const risk = board?.risks.find((r) => r.ro_id === ro.id)
    const times = [ro.start, ro.end, risk?.need_by, ...(risk?.parts.map((p) => p.earliest_ready) ?? [])].filter((v): v is number => v != null)
    const x = (t: number) => 156 + ((t - DAY_START) / 60) * pxPerHour
    const lo = x(Math.min(...times)) - 40
    const hi = x(Math.max(...times)) + 40
    if (lo >= el.scrollLeft + 156 && hi <= el.scrollLeft + el.clientWidth) return
    el.scrollTo({ left: Math.max(0, lo - 156 - 24), behavior: "smooth" })
  }, [selectedId, pxPerHour, board])
  const risks = board?.risks ?? []
  const red = risks.filter((r) => r.level === "red").length
  const atStake = risks.reduce((s, r) => s + r.cost_of_delay, 0)
  const open = ros.filter((r) => !r.is_flex && ["scheduled", "checked_in", "in_progress", "waiting_on_parts"].includes(r.status))
  // A promise is at risk for a part (stalled, or the part lands too late) or for the plan itself
  // (the job is scheduled to finish after the time the customer was given).
  const promisesAtRisk = new Set([
    ...risks
      .filter((r) => {
        const ro = roMap.get(r.ro_id)
        return ro && (r.stalled || (r.need_by ?? 0) + r.expected_delay_minutes > ro.promise_time - 30)
      })
      .map((r) => r.ro_id),
    ...open.filter((r) => r.end != null && r.end > r.promise_time).map((r) => r.id),
  ]).size

  if (boardFailed && !board) {
    return <QueryError what="the shop board" error={boardError} onRetry={() => void refetchBoard()} className="m-6" />
  }
  return (
    <div className="flex h-full min-h-0 flex-col">
      {canPlan && (
        <WalkInSheet
          open={walkInOpen}
          onOpenChange={setWalkIn}
          storeId={storeId}
          onBooked={(roId) =>
            setParams(
              (p) => {
                p.delete("walkin") // one update: close the sheet and open the new RO together
                p.set("ro", roId)
                return p
              },
              { replace: true }
            )
          }
        />
      )}
      <PageHeader
        title="Control Tower"
        meta={
          board
            ? `${board.store.short_name} · ${board.bays.length} bays · ${board.technicians.length} technicians · ${open.length} open ROs`
            : undefined
        }
        actions={
          <>
            <MomentsMenu />
            {canPlan && (
              <Button data-tour="walkin" size="sm" variant="outline" className="gap-1.5" onClick={() => setWalkIn(true)} disabled={!board}>
                <CarProfileIcon /> New walk-in
              </Button>
            )}
            {canPlan && (
              <Button data-tour="replan" size="sm" variant="outline" className="ring-ai gap-1.5" onClick={() => runPlan()} disabled={propose.isPending || !board}>
                <AiMark className="size-3.5" />
                {propose.isPending ? "Re-planning…" : "Re-plan day"}
              </Button>
            )}
          </>
        }
      />
      <div className="flex shrink-0 overflow-x-auto border-b border-border bg-surface">
        <Stat icon={WarningIcon} better="down" label="At risk" value={String(risks.length)} hint={red ? `${red} critical` : "none critical"} tone={red ? "danger" : risks.length ? "warn" : undefined} />
        <Stat icon={HourglassMediumIcon} better="down" label="Idle bay-hours ahead" value={idleHours(gaps).toFixed(1)} hint={`from ${fmtClock(clock)}`} tone={gaps.length ? "warn" : undefined} />
        <Stat icon={CurrencyDollarIcon} better="down" label="Gross profit at stake" value={usd.format(atStake)} hint="if nothing changes" tone={atStake > 0 ? "danger" : undefined} />
        <Stat icon={ClockCountdownIcon} better="down" label="Promises at risk" value={String(promisesAtRisk)} hint={`of ${open.length} open`} />
        <AgentPulse storeId={storeId} changed={board} />
      </div>

      <div className="grid min-h-0 flex-1 grid-cols-[300px_minmax(0,1fr)_auto]">
        <Radar risks={risks} ros={roMap} loading={isLoading} selectedId={selectedId} onSelect={select} />
        <div className="flex min-h-0 min-w-0 flex-col bg-surface">
          <div className="flex h-9 shrink-0 items-center justify-between gap-4 border-b border-border px-4">
            {proposal ? (
              <div className="flex min-w-0 items-center gap-2 text-xs text-fg-2">
                <span className="ring-ai inline-flex h-5 items-center gap-1 rounded-sm px-1.5 text-2xs font-medium text-foreground">
                  <AiMark className="size-3" /> Preview
                </span>
                <span className="truncate">
                  {ghosts.length ? "Outlined jobs change. Dashed boxes show where they were." : highlight.size ? "Outlined jobs get their parts a new way; nobody's slot moves." : "Nothing on the board moves."}
                </span>
              </div>
            ) : (
              <Legend />
            )}
            <ToggleGroup
              type="single"
              size="sm"
              variant="outline"
              value={zoom}
              onValueChange={(v) => v && setZoom(v as Zoom)}
              aria-label="Timeline zoom"
            >
              <ToggleGroupItem value="fit" className="h-6 px-2 text-2xs">Day</ToggleGroupItem>
              <ToggleGroupItem value="hour" className="h-6 px-2 text-2xs">1h</ToggleGroupItem>
              <ToggleGroupItem value="half" className="h-6 px-2 text-2xs">30m</ToggleGroupItem>
            </ToggleGroup>
          </div>
          <div ref={scroller} className="min-h-0 flex-1 overflow-auto">
            <BayBoard
              pxPerHour={pxPerHour}
              bays={board?.bays}
              ros={ros}
              risks={riskMap}
              techs={techMap}
              gaps={gaps}
              loading={isLoading}
              clock={clock}
              openTime={board?.store.open_time ?? 450}
              closeTime={close_}
              selectedId={selectedId}
              onSelect={select}
              ghosts={ghosts}
              highlight={highlight}
              onMove={canPlan ? onMove : undefined}
            />
          </div>
          <FlexTray ros={flex} onSelect={select} />
        </div>
        <aside data-tour="inbox" className="flex min-h-0 w-[380px] flex-col border-l border-border bg-surface xl:w-[420px]">
          <AnimatePresence mode="wait" initial={false}>
            {propose.isPending ? (
              <motion.div key="planning" className="flex min-h-0 flex-1 flex-col" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
                <Planning jobs={open.length} />
              </motion.div>
            ) : proposal ? (
              <motion.div key={proposal.id} className="flex min-h-0 flex-1 flex-col" exit={{ opacity: 0 }}>
                <PlanPanel plan={proposal} applying={applyPlan.isPending} onApprove={approve} onDiscard={discard} onFocus={select} pinNote={pinNote} />
              </motion.div>
            ) : selectedId ? (
              <motion.div
                key={selectedId}
                className="flex min-h-0 flex-1 flex-col"
                initial={{ opacity: 0, x: 12 }}
                animate={{ opacity: 1, x: 0 }}
                exit={{ opacity: 0, x: 12 }}
                transition={{ duration: 0.18 }}
              >
                <RoPanel roId={selectedId} techs={techMap} onClose={close} />
              </motion.div>
            ) : (
              <motion.div key="side" className="flex min-h-0 flex-1 flex-col" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
                {hasInbox && <AsideTabs tab={tab} onTab={setTab} waiting={waiting} />}
                <div id="aside-panel" role={hasInbox ? "tabpanel" : undefined} aria-labelledby={hasInbox ? `aside-tab-${tab}` : undefined} className="flex min-h-0 flex-1 flex-col">
                  {hasInbox && tab === "inbox" ? (
                    <ActionInbox storeId={storeId} onFocusRo={select} />
                  ) : (
                    <TechRoster techs={board?.technicians} ros={ros} clock={clock} loading={isLoading} hideHeader={hasInbox} />
                  )}
                </div>
              </motion.div>
            )}
          </AnimatePresence>
        </aside>
      </div>
    </div>
  )
}
