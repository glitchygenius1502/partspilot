import { CaretDownIcon, ProhibitIcon, SealCheckIcon, SpinnerIcon, UserCheckIcon } from "@phosphor-icons/react"
import { useState } from "react"
import { toast } from "sonner"

import { AiAttribution } from "@/components/brand/AiMark"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { ApiError } from "@/lib/api/client"
import type { SourceOption, SourcingResult } from "@/lib/api/types"
import { useWhatIf } from "@/lib/plan"
import { useExecuteSource, useSources } from "@/lib/sourcing"
import { fmtClock, usd, usd2 } from "@/lib/time"
import { cn } from "@/lib/utils"

import { KIND_ICON, METHOD, PART_TYPE_LABEL, actionLabel } from "./labels"

function Net({ value }: { value: number }) {
  const pos = value >= 0
  return (
    <span className={cn("font-mono text-xs font-medium tabular", pos ? "text-ok" : "text-danger")}>
      {pos ? "+" : "−"}
      {usd.format(Math.abs(value))}
    </span>
  )
}

function OptionRow({
  o,
  result,
  recommended,
  canAct,
  pending,
  onRun,
  roId,
}: {
  roId: string
  o: SourceOption
  result: SourcingResult
  recommended: boolean
  canAct: boolean
  pending: boolean
  onRun: (o: SourceOption) => void
}) {
  const [open, setOpen] = useState(false)
  const whatIf = useWhatIf(roId)
  const KindIcon = KIND_ICON[o.kind]
  const M = METHOD[o.method]
  const late = o.ready_p80 > result.need_by
  return (
    <li className={cn("rounded-md border", recommended ? "ring-ai border-transparent" : "border-border", !o.allowed && "opacity-60")}>
      <div className="flex items-center gap-2.5 px-2.5 py-2">
        <span className="w-4 shrink-0 text-center font-mono text-2xs text-fg-3 tabular">{o.rank}</span>
        <KindIcon className="size-4 shrink-0 text-fg-3" />
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          className="min-w-0 flex-1 text-left focus-visible:outline-none"
          aria-expanded={open}
        >
          <span className="flex items-center gap-1.5">
            <span className="truncate text-sm text-foreground">{o.source_name}</span>
            {o.part_type !== "oem" && <Badge variant="warn">{PART_TYPE_LABEL[o.part_type]}</Badge>}
          </span>
          <span className="flex flex-wrap items-center gap-x-1.5 text-2xs text-fg-3">
            <span className="flex items-center gap-1 whitespace-nowrap">
              <M.icon className="size-3" />
              {M.label}
            </span>
            <span className={cn("font-mono whitespace-nowrap tabular", late ? "text-warn" : "text-fg-2")}>ready {fmtClock(o.ready_p80)}</span>
            {o.distance_mi != null && <span className="whitespace-nowrap">{o.distance_mi.toFixed(0)} mi</span>}
          </span>
        </button>
        <span className="flex shrink-0 flex-col items-end leading-tight">
          <Net value={o.net_value} />
          <span className="font-mono text-2xs text-fg-3 tabular">{usd2.format(o.landed_cost)}</span>
        </span>
        {o.allowed ? (
          <Button
            size="xs"
            variant={recommended ? "default" : "outline"}
            disabled={!canAct || pending}
            onClick={() => onRun(o)}
            aria-label={`${actionLabel(o)} from ${o.source_name}`}
          >
            {pending ? <SpinnerIcon className="animate-spin" /> : actionLabel(o)}
          </Button>
        ) : (
          <Tooltip>
            <TooltipTrigger asChild>
              <span className="grid size-6 place-items-center text-fg-3" aria-label={o.blocked_reason ?? "Not allowed"}>
                <ProhibitIcon className="size-4" />
              </span>
            </TooltipTrigger>
            <TooltipContent>{o.blocked_reason}</TooltipContent>
          </Tooltip>
        )}
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          className="text-fg-3 hover:text-foreground"
          aria-label={open ? "Hide details" : "Show details"}
        >
          <CaretDownIcon className={cn("size-3.5 transition-transform", open && "rotate-180")} />
        </button>
      </div>
      {(o.needs_consent || o.needs_supplier_approval) && (
        <div className="flex flex-wrap gap-1.5 px-2.5 pb-2 pl-[2.6rem]">
          {o.needs_consent && (
            <Badge variant="warn">
              <UserCheckIcon /> Customer must approve a non-OEM part
            </Badge>
          )}
          {o.needs_supplier_approval && (
            <Badge variant="info">
              <SealCheckIcon /> Needs approval at {o.source_name}
            </Badge>
          )}
        </div>
      )}
      {open && (
        <div className="space-y-2 border-t border-border px-3 py-2.5 pl-[2.6rem] text-xs">
          <dl className="grid grid-cols-4 gap-2">
            {[
              ["Landed", usd2.format(o.landed_cost)],
              ["Parts margin", usd2.format(o.parts_gp)],
              ["Delay cost", usd2.format(o.delay_cost)],
              ["Confidence", `${Math.round(o.confidence * 100)}%`],
            ].map(([k, v]) => (
              <div key={k}>
                <dt className="text-fg-3">{k}</dt>
                <dd className="mt-0.5 font-mono text-foreground tabular">{v}</dd>
              </div>
            ))}
          </dl>
          <div className="font-mono text-2xs text-fg-3">
            {o.part_no} · {o.brand} · {o.qty} × {usd2.format(o.unit_cost)}
            {o.freight > 0 && ` + ${usd2.format(o.freight)} freight`} · ETA {fmtClock(o.ready_p50)} (P80 {fmtClock(o.ready_p80)})
          </div>
          {o.notes.length > 0 && (
            <ul className="space-y-0.5 text-fg-2">
              {o.notes.map((n) => (
                <li key={n}>· {n}</li>
              ))}
            </ul>
          )}
          {o.allowed && !recommended && (
            <div className="pt-1">
              {whatIf.data ? (
                <p className={cn("rounded-sm px-2.5 py-2 text-xs leading-snug", whatIf.data.delta < -1 ? "bg-warn-soft text-foreground" : "bg-ok-soft text-foreground")}>
                  {whatIf.data.summary}
                </p>
              ) : (
                <Button
                  variant="outline"
                  size="xs"
                  disabled={whatIf.isPending}
                  onClick={() => whatIf.mutate({ line_id: result.line_id, part_no: result.part_no, option_id: o.id })}
                >
                  {whatIf.isPending ? <SpinnerIcon className="animate-spin" /> : null}
                  {whatIf.isPending ? "Re-planning the day with this choice…" : "What if we use this instead?"}
                </Button>
              )}
              {whatIf.isError && <p className="mt-1 text-2xs text-danger">{whatIf.error instanceof ApiError ? whatIf.error.detail : "Couldn't evaluate it."}</p>}
            </div>
          )}
        </div>
      )}
    </li>
  )
}

function ResultCard({ result, roId, canAct }: { result: SourcingResult; roId: string; canAct: boolean }) {
  const [showAll, setShowAll] = useState(false)
  const [showAlternatives, setShowAlternatives] = useState(false)
  const run = useExecuteSource(roId)
  const options = showAll ? result.options : result.options.slice(0, 4)

  const onRun = (o: SourceOption) =>
    run.mutate(
      { line_id: result.line_id, part_no: result.part_no, option_id: o.id },
      {
        onSuccess: (out) => {
          if (out.kind === "transfer" && out.transfer) {
            const st = out.transfer.status
            const title =
              st === "pending_approval"
                ? `Request sent to ${o.source_name}`
                : st === "declined"
                  ? `${o.source_name} can't spare it`
                  : `Transfer from ${o.source_name} approved`
            const fn = st === "declined" ? toast.error : toast.success
            fn(title, { description: out.message })
          } else {
            toast.success(out.kind === "order" ? `Ordered from ${o.source_name}` : "Reserved", { description: `${result.description} · ready ${fmtClock(o.ready_p80)}` })
          }
        },
        onError: (e) => toast.error("Couldn't do that", { description: e instanceof ApiError ? e.detail : undefined }),
      }
    )

  return (
    <div>
      <div className="flex items-baseline justify-between gap-2">
        <span className="text-sm font-medium text-foreground">
          {result.description}
          {result.qty > 1 && <span className="text-fg-3"> × {result.qty}</span>}
        </span>
        <span className="font-mono text-2xs text-fg-3 tabular">needed {fmtClock(result.need_by)}</span>
      </div>
      {result.in_flight ? (
        <div className="mt-2 flex items-center gap-2 rounded-md border border-info/30 bg-info-soft px-3 py-2 text-xs text-foreground">
          <SpinnerIcon className="size-3.5 shrink-0 animate-spin text-info [animation-duration:2.5s]" />
          <span className="flex-1">{result.in_flight}</span>
          <Button variant="ghost" size="xs" onClick={() => setShowAlternatives((v) => !v)}>
            {showAlternatives ? "Hide alternatives" : "Alternatives"}
          </Button>
        </div>
      ) : (
        <div className="mt-2 rounded-md bg-surface-2 px-3 py-2 text-xs leading-relaxed text-fg-2">
          <AiAttribution className="mr-1.5 align-[-3px]">Recommends</AiAttribution>
          {result.summary}
        </div>
      )}
      {(!result.in_flight || showAlternatives) && (
      <ul className="mt-2 space-y-1.5" aria-label={`Sources for ${result.description}`}>
        {options.map((o) => (
          <OptionRow
            key={o.id}
            roId={roId}
            o={o}
            result={result}
            recommended={o.id === result.recommended_id}
            canAct={canAct && !result.in_flight}
            pending={run.isPending && run.variables?.option_id === o.id}
            onRun={onRun}
          />
        ))}
      </ul>
      )}
      {(!result.in_flight || showAlternatives) && result.options.length > 4 && (
        <Button variant="ghost" size="xs" className="mt-1.5" onClick={() => setShowAll((v) => !v)}>
          {showAll ? "Show fewer" : `Show all ${result.options.length} options`}
        </Button>
      )}
    </div>
  )
}

export function SourcingPanel({ roId, canAct }: { roId: string; canAct: boolean }) {
  const { data, isLoading } = useSources(roId, true)
  if (isLoading) {
    return (
      <div className="space-y-2">
        <Skeleton className="h-4 w-40" />
        <Skeleton className="h-12 w-full" />
        <Skeleton className="h-10 w-full" />
        <Skeleton className="h-10 w-full" />
      </div>
    )
  }
  if (!data || data.length === 0) return null
  return (
    <div className="space-y-5">
      {data.map((r) => (
        <ResultCard key={r.line_id + r.part_no} result={r} roId={roId} canAct={canAct} />
      ))}
    </div>
  )
}
