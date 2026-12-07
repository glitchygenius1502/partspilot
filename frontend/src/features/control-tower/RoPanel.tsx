import {
  ChatCircleTextIcon,
  ClockCounterClockwiseIcon,
  HandshakeIcon,
  ListChecksIcon,
  TruckIcon,
  ClockIcon,
  LockSimpleIcon,
  PackageIcon,
  SparkleIcon,
  WarningIcon,
  WarningOctagonIcon,
  WrenchIcon,
  XIcon,
} from "@phosphor-icons/react"
import { useEffect, useState } from "react"
import { toast } from "sonner"

import { StatusDot } from "@/components/common/StatusDot"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Progress } from "@/components/ui/progress"
import { Skeleton } from "@/components/ui/skeleton"
import type { PartCheck, RODetail, Technician } from "@/lib/api/types"
import { ApiError } from "@/lib/api/client"
import { useCanDecide, useRecordAuthorization } from "@/lib/governance"
import { whenDone } from "@/lib/mutation"
import { useStores } from "@/lib/queries"
import { useSession } from "@/lib/session"
import { useRoDetail } from "@/lib/shop"
import { AiMark } from "@/components/brand/AiMark"
import { ActionCard, ActionRow } from "@/features/governance/ActionCard"
import { CountTask } from "@/features/governance/CountTask"
import { MessageThread } from "@/features/governance/MessageThread"
import { AgentConversation } from "@/features/sourcing/AgentConversation"
import { SourcingPanel } from "@/features/sourcing/SourcingPanel"
import { fmtClock, fmtDuration, fmtRange, inr } from "@/lib/time"
import { cn, isTypingTarget } from "@/lib/utils"

import {
  CHECKPOINT_LABEL,
  COVERAGE_LABEL,
  COVERAGE_TONE,
  LANG_LABEL,
  PAY_LABEL,
  RISK_LABEL,
  STATUS_LABEL,
  STATUS_TONE,
} from "./labels"

function Section({ title, icon, children, aside }: { title: string; icon: React.ReactNode; children: React.ReactNode; aside?: React.ReactNode }) {
  return (
    <section className="border-b border-border px-5 py-4 last:border-b-0">
      <h3 className="mb-3 flex items-center gap-1.5 text-2xs font-medium tracking-wide text-fg-3 uppercase [&_svg]:size-3.5">
        {icon}
        {title}
        {aside && <span className="ml-auto normal-case tracking-normal">{aside}</span>}
      </h3>
      {children}
    </section>
  )
}

function coverageDetail(pc: PartCheck): string {
  switch (pc.coverage) {
    case "issued":
      return "With the technician"
    case "reserved":
      return pc.bin ? `Held in bin ${pc.bin}` : "Held on the shelf"
    case "available":
      return `${pc.atp_at_need} free at ${fmtClock(pc.need_by)}`
    case "inbound":
      return `${pc.inbound_source ?? "Inbound"} · ETA ${fmtClock(pc.eta_p50 ?? 0)}`
    case "short":
      return pc.earliest_ready != null ? `Earliest ${fmtClock(pc.earliest_ready)}` : "Nothing coming today"
  }
}

function PartRow({ pc }: { pc: PartCheck }) {
  const tone = COVERAGE_TONE[pc.coverage]
  return (
    <li className="flex items-start gap-3 py-2">
      <div className="min-w-0 flex-1">
        <div className="flex items-baseline gap-2">
          <span className="font-mono text-xs text-foreground">{pc.part_no}</span>
          {pc.qty > 1 && <span className="font-mono text-2xs text-fg-3">× {pc.qty}</span>}
        </div>
        <div className="truncate text-xs text-fg-3">
          {pc.description} · {inr.format(pc.unit_cost)}
        </div>
        {pc.stock_confidence < 0.9 && pc.coverage !== "short" && (
          <div className="mt-1.5 flex items-center gap-2 text-2xs text-warn">
            <Progress value={pc.stock_confidence * 100} className="h-1 w-16" />
            {Math.round(pc.stock_confidence * 100)}% shelf confidence
          </div>
        )}
      </div>
      <div className="flex shrink-0 flex-col items-end gap-1">
        <Badge variant={tone}>{COVERAGE_LABEL[pc.coverage]}</Badge>
        <span className="text-2xs text-fg-3">{coverageDetail(pc)}</span>
      </div>
    </li>
  )
}

/** The customer answered on the phone or at the counter: record it so the work can go ahead (or come off). */
function RecordAnswer({ roId, lineId, name }: { roId: string; lineId: string; name: string }) {
  const record = useRecordAuthorization(roId)
  const [how, setHow] = useState<"by phone" | "in person">("by phone")
  const answer = (approved: boolean) =>
    whenDone(
      record.mutateAsync({ lineId, approved, how }),
      () => toast(approved ? `Recorded: ${name} approved` : `Recorded: ${name} declined`),
      (e) => toast.error("Couldn't record that", { description: e instanceof ApiError ? e.detail : undefined })
    )
  return (
    <div className="mt-2 flex flex-wrap items-center gap-2 rounded-md border border-dashed border-border-strong px-2.5 py-2 text-2xs text-fg-3">
      <span>{name} answered</span>
      <select
        value={how}
        onChange={(e) => setHow(e.target.value as "by phone" | "in person")}
        aria-label="How the customer answered"
        className="h-6 rounded-sm border border-border bg-background px-1 text-2xs text-fg-2"
      >
        <option value="by phone">by phone</option>
        <option value="in person">in person</option>
      </select>
      <Button size="xs" variant="outline" disabled={record.isPending} onClick={() => answer(true)}>
        Approved
      </Button>
      <Button size="xs" variant="ghost" disabled={record.isPending} onClick={() => answer(false)}>
        Declined
      </Button>
    </div>
  )
}

function Header({ d, tech, onClose }: { d: RODetail; tech: Technician | undefined; onClose: () => void }) {
  const { ro, vehicle, customer } = d
  return (
    <header className="border-b border-border px-5 pt-4 pb-4">
      <div className="flex items-center gap-2">
        <h2 tabIndex={-1} data-focus-fallback className="rounded-xs font-mono text-base font-semibold tracking-tight outline-none focus-visible:ring-2 focus-visible:ring-ring">
          RO {ro.number}
        </h2>
        <span className="flex items-center gap-1.5 text-xs text-fg-2">
          <StatusDot tone={STATUS_TONE[ro.status]} pulse={ro.status === "in_progress"} />
          {STATUS_LABEL[ro.status]}
        </span>
        {ro.pinned && (
          <Badge variant="danger">
            <LockSimpleIcon weight="fill" /> On the lift
          </Badge>
        )}
        <Button variant="ghost" size="icon-sm" className="ml-auto" onClick={onClose} aria-label="Close details">
          <XIcon />
        </Button>
      </div>
      <div className="mt-1 text-sm text-foreground">
        {vehicle.year} {vehicle.make} {vehicle.model} {vehicle.trim}
        <span className="text-fg-3"> · {vehicle.mileage.toLocaleString("en-IN")} km</span>
      </div>
      <div className="mt-0.5 font-mono text-2xs tracking-wide text-fg-3">{vehicle.vin}</div>
      <dl className="mt-3 grid grid-cols-[1fr_1.4fr_0.8fr] gap-3 text-xs">
        <div>
          <dt className="text-fg-3">Customer</dt>
          <dd className="mt-0.5 text-foreground">
            {ro.customer_label}
            {customer.language !== "en" && <span className="text-fg-3"> · {LANG_LABEL[customer.language]}</span>}
          </dd>
        </div>
        <div>
          <dt className="text-fg-3">Slot</dt>
          <dd className="mt-0.5 font-mono text-foreground tabular">
            {ro.start != null ? fmtRange(ro.start, ro.end ?? ro.start) : "Unscheduled"}
          </dd>
        </div>
        <div>
          <dt className="text-fg-3">Promise</dt>
          <dd className="mt-0.5 font-mono text-foreground tabular">{fmtClock(ro.promise_time)}</dd>
        </div>
      </dl>
      <div className="mt-3 flex flex-wrap gap-1.5">
        <Badge variant="outline">{ro.waiter ? "Waiting at the store" : "Drop-off"}</Badge>
        <Badge variant="outline">{PAY_LABEL[ro.pay_type]}</Badge>
        {tech && (
          <Badge variant="outline">
            <WrenchIcon /> {tech.name}
          </Badge>
        )}
        {ro.channel === "online" && <Badge variant="brand">Booked online</Badge>}
        {ro.is_flex && <Badge variant="info">Flex backlog</Badge>}
      </div>
      {ro.note && <p className="mt-3 rounded-sm bg-surface-2 px-2.5 py-2 text-xs text-fg-2">{ro.note}</p>}
    </header>
  )
}

export function RoPanel({
  roId,
  techs,
  onClose,
}: {
  roId: string
  techs: Map<string, Technician>
  onClose: () => void
}) {
  const { data: d, isLoading, isError } = useRoDetail(roId)
  const persona = useSession((s) => s.persona)
  const { data: stores } = useStores()
  const canDecide = useCanDecide()
  const storeNames = Object.fromEntries((stores ?? []).map((s) => [s.id, s.short_name]))

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && !isTypingTarget(e) && onClose()
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [onClose])

  if (isLoading || !d) {
    return (
      <div className="space-y-3 p-5" aria-busy="true">
        {isError ? (
          <p className="text-sm text-fg-3">Couldn't load this repair order.</p>
        ) : (
          <>
            <Skeleton className="h-5 w-32" />
            <Skeleton className="h-4 w-56" />
            <Skeleton className="h-24 w-full" />
            <Skeleton className="h-40 w-full" />
          </>
        )}
      </div>
    )
  }

  const risk = d.risk
  const red = risk?.level === "red"
  // Short, or on order but likely late: either way a faster source may save the promise.
  const hasShort = d.parts.some((p) => p.coverage === "short" || (p.coverage === "inbound" && p.p_not_ready >= 0.5))
  const canAct =
    !!persona && persona.store_id === d.ro.store_id && ["service_manager", "advisor", "parts_manager"].includes(persona.role)
  const pendingActions = d.actions.filter((a) => a.status === "pending_approval")
  const decidedActions = d.actions.filter((a) => a.status !== "pending_approval" && a.status !== "proposed")
  const sentTexts = d.messages.filter((m) => m.status === "delivered" || m.status === "replied")
  const canAnswer = !!persona && persona.store_id === d.ro.store_id && ["service_manager", "advisor"].includes(persona.role)
  return (
    <div className="flex min-h-0 flex-1 flex-col" aria-label={`Repair order ${d.ro.number}`} data-focus-scope>
      <Header d={d} tech={d.ro.tech_id ? techs.get(d.ro.tech_id) : undefined} onClose={onClose} />
      <div className="min-h-0 flex-1 overflow-auto">
        {risk && (
          <section className={cn("border-b border-border px-5 py-4", red ? "bg-danger-soft/50" : "bg-warn-soft/50")}>
            <div className="flex items-start gap-2.5">
              {red ? (
                <WarningOctagonIcon weight="fill" className="mt-0.5 size-5 shrink-0 text-danger" />
              ) : (
                <WarningIcon weight="fill" className="mt-0.5 size-5 shrink-0 text-warn" />
              )}
              <div className="min-w-0 flex-1">
                <div className="flex items-baseline justify-between gap-2">
                  <span className={cn("text-sm font-semibold", red ? "text-danger" : "text-warn")}>
                    {RISK_LABEL[risk.level]} · {risk.headline}
                  </span>
                </div>
                <ul className="mt-2 space-y-1.5">
                  {risk.reasons.map((r) => (
                    <li key={r.code + r.text} className="flex gap-2 text-sm leading-snug text-fg-2">
                      <span
                        className={cn(
                          "mt-[7px] size-1.5 shrink-0 rounded-full",
                          r.severity === "red" ? "bg-danger" : r.severity === "amber" ? "bg-warn" : "bg-ok"
                        )}
                      />
                      {r.text}
                    </li>
                  ))}
                </ul>
                <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-fg-3">
                  <span className="flex items-center gap-1">
                    <ClockIcon /> {CHECKPOINT_LABEL[risk.checkpoint]} · {fmtClock(risk.detected_at)}
                  </span>
                  {risk.expected_delay_minutes > 0 && <span>Delay if nothing changes: {fmtDuration(risk.expected_delay_minutes)}</span>}
                  {risk.cost_of_delay > 0 && (
                    <span className="font-mono text-fg-2 tabular">{inr.format(risk.cost_of_delay)} at stake</span>
                  )}
                </div>
              </div>
            </div>
          </section>
        )}

        {(pendingActions.length > 0 || decidedActions.length > 0) && (
          <Section title="PartsPilot actions" icon={<AiMark />} aside={pendingActions.length ? <span className="text-warn">{pendingActions.length} waiting</span> : undefined}>
            <div className="space-y-3">
              {pendingActions.map((a) => (
                <ActionCard key={a.id} action={a} canDecide={canDecide(a)} />
              ))}
            </div>
            {decidedActions.length > 0 && (
              <ul className={cn("divide-y divide-border", pendingActions.length > 0 && "mt-2")}>
                {decidedActions.map((a) => (
                  <ActionRow key={a.id} action={a} canUndo={canDecide(a)} compact />
                ))}
              </ul>
            )}
          </Section>
        )}

        {sentTexts.length > 0 && (
          <Section title="Customer texts" icon={<ChatCircleTextIcon />}>
            <MessageThread roId={d.ro.id} messages={d.messages} canSimulate={canAct} />
          </Section>
        )}

        {d.shelf_checks.length > 0 && (
          <Section title="Shelf counts" icon={<ListChecksIcon />}>
            <div className="space-y-2">
              {d.shelf_checks.map((c) => (
                <CountTask key={c.id} check={c} canCount={canAct} />
              ))}
            </div>
          </Section>
        )}

        {hasShort && (
          <Section
            title="Sourcing"
            icon={<TruckIcon />}
            aside={!canAct ? <span className="text-fg-4">view only</span> : <span className="text-fg-4">ranked by net value</span>}
          >
            <SourcingPanel roId={d.ro.id} canAct={canAct} />
          </Section>
        )}

        {(d.transfers.length > 0 || d.orders.length > 0) && (
          <Section title="Transfers and orders" icon={<HandshakeIcon />}>
            <div className="space-y-3">
              {d.transfers.map((x) => (
                <AgentConversation key={x.id} xfer={x} storeNames={storeNames} viewerStore={d.ro.store_id} />
              ))}
              {d.orders.map((po) => (
                <div key={po.id} className="flex items-center gap-2 rounded-md border border-border px-3 py-2 text-xs">
                  <TruckIcon className="size-4 text-fg-3" />
                  <span className="text-foreground">{po.vendor_name}</span>
                  <span className="font-mono text-fg-3">
                    {po.qty} × {po.part_no}
                  </span>
                  {po.substituted_for && <Badge variant="warn">replaces {po.substituted_for}</Badge>}
                  <span className="ml-auto font-mono text-fg-3 tabular">{fmtClock(po.created_at)}</span>
                </div>
              ))}
            </div>
          </Section>
        )}

        <Section title="Work and parts" icon={<PackageIcon />}>
          <div className="space-y-4">
            {d.ro.lines.map((line) => {
              const checks = d.parts.filter((p) => p.line_id === line.id)
              return (
                <div key={line.id}>
                  <div className="flex items-baseline gap-2">
                    <span className="text-sm font-medium text-foreground">{line.description}</span>
                    <span className="font-mono text-2xs text-fg-3">{line.op_code}</span>
                    <span className="ml-auto font-mono text-2xs text-fg-3 tabular">{line.flat_rate_hours.toFixed(1)} h</span>
                  </div>
                  {line.added_mid_repair && (
                    <div className="mt-1 flex items-center gap-2 text-2xs text-warn">
                      Found on the lift at {fmtClock(line.added_at ?? 0)}
                      {!line.authorized && <Badge variant="warn">Waiting for the customer's OK</Badge>}
                      {line.authorized && d.messages.some((m) => m.line_id === line.id && m.reply_index === 0) && (
                        <Badge variant="ok">Customer approved</Badge>
                      )}
                    </div>
                  )}
                  {!line.authorized && canAnswer && <RecordAnswer roId={d.ro.id} lineId={line.id} name={d.customer.first_name} />}
                  {checks.length > 0 ? (
                    <ul className="mt-1 divide-y divide-border">
                      {checks.map((pc) => (
                        <PartRow key={pc.part_no + pc.line_id} pc={pc} />
                      ))}
                    </ul>
                  ) : (
                    <p className="mt-1 text-xs text-fg-3">Labour only. No parts needed.</p>
                  )}
                </div>
              )
            })}
            {d.ro.declined.length > 0 && (
              <p className="text-xs text-fg-3">
                Declined by the customer: <span className="text-fg-2">{d.ro.declined.join(", ")}</span>
              </p>
            )}
          </div>
        </Section>

        {d.addons.length > 0 && (
          <Section
            title="Likely findings"
            icon={<SparkleIcon />}
            aside={<span className="text-fg-4">{d.addons.some((a) => a.learned_from > 0) ? "learned from history" : "rule of thumb"}</span>}
          >
            <ul className="space-y-2.5">
              {d.addons.map((a) => {
                const unstocked = a.part_no != null && a.on_hand === 0
                return (
                  <li key={a.op_code} className="text-xs">
                    <div className="flex items-center gap-2">
                      <span className="w-9 shrink-0 font-mono text-fg-2 tabular">{Math.round(a.probability * 100)}%</span>
                      <Progress value={a.probability * 100} className="h-1 w-14 shrink-0" />
                      <span className="min-w-0 flex-1 truncate text-foreground">{a.description}</span>
                      {a.part_no && (
                        <Badge variant={unstocked ? "warn" : "default"}>{unstocked ? "0 on hand" : `${a.on_hand} on hand`}</Badge>
                      )}
                    </div>
                    <p className="mt-0.5 pl-11 text-fg-3">
                      {a.learned_from > 0
                        ? `Found on ${Math.round(a.probability * 100)}% of ${a.learned_from} similar jobs here (rule of thumb: ${Math.round(a.rule_probability * 100)}%).`
                        : a.basis}
                    </p>
                  </li>
                )
              })}
            </ul>
          </Section>
        )}

        {d.timeline.length > 0 && (
          <Section title="Timeline" icon={<ClockCounterClockwiseIcon />}>
            <ol className="relative space-y-2.5 border-l border-border pl-4">
              {[...d.timeline].reverse().map((e, i) => (
                <li key={i} className="relative text-xs">
                  <span className="absolute top-1.5 -left-[19px] size-1.5 rounded-full bg-fg-4" />
                  <span className="font-mono text-fg-3 tabular">{fmtClock(e.t)}</span>
                  <span className="ml-2 text-fg-2">{e.text}</span>
                </li>
              ))}
            </ol>
          </Section>
        )}
      </div>
    </div>
  )
}
