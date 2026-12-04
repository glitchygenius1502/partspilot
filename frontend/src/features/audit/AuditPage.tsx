import { CaretRightIcon, FingerprintIcon, MagnifyingGlassIcon, SealCheckIcon, SealWarningIcon } from "@phosphor-icons/react"
import { Fragment, useMemo, useState } from "react"
import { useNavigate } from "react-router"
import { toast } from "sonner"

import { AiAttribution } from "@/components/brand/AiMark"
import { EmptyState } from "@/components/common/EmptyState"
import { PAGE_BODY } from "@/components/common/page"
import { PageHeader } from "@/components/common/PageHeader"
import { QueryError } from "@/components/common/QueryError"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { ActionRow } from "@/features/governance/ActionCard"
import { ApiError } from "@/lib/api/client"
import type { AuditEntry } from "@/lib/api/types"
import { useActions, useAudit, useCanDecide, useOwnStore, useTamper } from "@/lib/governance"
import { useStores } from "@/lib/queries"
import { fmtClock } from "@/lib/time"
import { useUi, useViewStoreId } from "@/lib/ui"
import { cn } from "@/lib/utils"

type Filter = "all" | "decisions" | "events" | "policy"

const KIND_LABEL: Record<string, string> = {
  "action.proposed": "Proposed",
  "action.approved": "Approved",
  "action.auto": "Ran on its own",
  "action.rejected": "Rejected",
  "action.undone": "Undone",
  "action.failed": "Couldn't run",
  "action.expired": "No longer needed",
  "action.blocked": "Blocked by policy",
  "policy.updated": "Policy",
  "session.started": "Start",
}

function kindLabel(kind: string) {
  return KIND_LABEL[kind] ?? (kind.startsWith("event.") ? "Event" : kind)
}

function kindTone(kind: string): "default" | "ok" | "warn" | "danger" | "info" | "brand" | "ai" {
  if (kind === "action.auto") return "ai"
  if (kind === "action.approved") return "ok"
  if (kind === "action.proposed") return "info"
  if (kind === "action.failed" || kind === "action.blocked") return "danger"
  if (kind === "action.undone" || kind === "action.rejected") return "warn"
  if (kind === "policy.updated") return "brand"
  return "default"
}

function short(hash: string) {
  return `${hash.slice(0, 6)}…${hash.slice(-4)}`
}

function matches(e: AuditEntry, f: Filter, q: string) {
  if (f === "decisions" && !e.kind.startsWith("action.")) return false
  if (f === "events" && !e.kind.startsWith("event.")) return false
  if (f === "policy" && e.kind !== "policy.updated") return false
  if (!q) return true
  const hay = `${e.summary} ${e.actor} ${e.rationale} ${e.kind}`.toLowerCase()
  return hay.includes(q.toLowerCase())
}

/** The last few entries as linked blocks: each carries the hash of the one before it. */
function ChainLinks({ entries, brokenAt }: { entries: { seq: number; hash: string }[]; brokenAt: number | null | undefined }) {
  const last = [...entries].sort((a, b) => a.seq - b.seq).slice(-7)
  return (
    <ol className="flex w-full items-center gap-1 overflow-x-auto pt-2" aria-label="The latest entries, each linked to the one before">
      {last.map((e, i) => {
        const bad = brokenAt != null && e.seq >= brokenAt
        return (
          <li key={e.seq} className="flex items-center gap-1">
            {i > 0 && (
              <span aria-hidden="true" className={cn("h-px w-6", bad ? "border-t border-dashed border-danger" : "bg-ok/50")} />
            )}
            <span
              className={cn(
                "rounded-lg border px-2 py-1 font-mono text-2xs whitespace-nowrap tabular",
                bad ? "border-danger/50 bg-danger-soft text-danger" : "border-ok/30 bg-surface/70 text-fg-2"
              )}
            >
              <span className="text-fg-3">#{e.seq}</span> {short(e.hash)}
            </span>
          </li>
        )
      })}
    </ol>
  )
}

export function AuditPage() {
  const { storeId: ownStore, persona } = useOwnStore()
  const storeId = useViewStoreId()
  const { data: page, isLoading, isError, error, refetch } = useAudit(storeId)
  const { data: actions } = useActions(ownStore, storeId === ownStore) // undo lives with your own store
  const { data: stores } = useStores()
  const tamper = useTamper()
  const canDecide = useCanDecide()
  const navigate = useNavigate()
  const setViewStore = useUi((s) => s.setViewStore)
  const [filter, setFilter] = useState<Filter>("all")
  const [q, setQ] = useState("")
  const [open, setOpen] = useState<number | null>(null)
  const byAction = useMemo(() => new Map((actions ?? []).map((a) => [a.id, a])), [actions])
  const rows = (page?.entries ?? []).filter((e) => matches(e, filter, q))
  const check = page?.check
  const manager = persona?.role === "service_manager" || persona?.role === "parts_manager"
  const store = stores?.find((s) => s.id === storeId)

  // The server knows whether an entry is edited: the chain says where it breaks.
  const tampered = check && !check.ok ? check.broken_at : null
  const runTamper = () => {
    const target = tampered ?? page?.entries.find((e) => e.kind.startsWith("action."))?.seq ?? page?.entries[0]?.seq
    if (target == null) return
    tamper.mutate(target, {
      onSuccess: (r) => {
        if (r.tampered) toast.error(`Entry #${r.seq} was edited`, { description: `The chain breaks at #${r.check.broken_at}. Every later hash no longer matches.` })
        else toast.success("Entry restored", { description: "The chain verifies again." })
      },
      onError: (e) => toast.error("Couldn't run the test", { description: e instanceof ApiError ? e.detail : undefined }),
    })
  }

  if (isError && !page) {
    return (
      <div className="flex h-full min-h-0 flex-col">
        <PageHeader title="Audit log" />
        <QueryError what="the audit log" error={error} onRetry={() => void refetch()} className="m-6" />
      </div>
    )
  }
  return (
    <div className="flex h-full min-h-0 flex-col">
      <PageHeader
        title="Audit log"
        meta={page ? `${store?.short_name ?? storeId} · ${page.total} entries` : undefined}
        actions={
          manager && (
            <Button size="sm" variant="outline" onClick={runTamper} disabled={tamper.isPending || !page?.entries.length}>
              {tampered != null ? "Undo the edit" : "Tamper test"}
            </Button>
          )
        }
      />
      <div className="min-h-0 flex-1 overflow-auto">
        <div className={cn(PAGE_BODY, "space-y-4")}>
          {check && (
            <section
              aria-live="polite"
              className={cn(
                "relative flex flex-wrap items-start gap-3 overflow-hidden rounded-2xl border px-5 py-4",
                check.ok ? "border-ok/30 bg-ok-soft/40" : "border-danger/40 bg-danger-soft/60"
              )}
            >
              <span
                aria-hidden="true"
                className={cn("grid size-10 shrink-0 place-items-center rounded-xl", check.ok ? "bg-ok-soft text-ok shadow-[0_0_24px_-6px_var(--ok)]" : "bg-danger-soft text-danger shadow-[0_0_24px_-6px_var(--danger)]")}
              >
                {check.ok ? <SealCheckIcon weight="fill" className="size-6" /> : <SealWarningIcon weight="fill" className="size-6" />}
              </span>
              <div className="min-w-0 flex-1">
                <div className={cn("text-sm font-medium", check.ok ? "text-ok" : "text-danger")}>
                  {check.ok ? "Chain intact" : `Chain broken at entry #${check.broken_at}`}
                </div>
                <p className="mt-0.5 text-xs text-fg-2">
                  {check.ok
                    ? `Each of the ${check.entries} entries carries the SHA-256 of the one before it, so changing any past entry breaks every hash after it.`
                    : "An entry was changed after it was written. Its hash no longer matches what the next entry recorded."}
                </p>
              </div>
              <div className="shrink-0 text-right">
                <div className="text-2xs text-fg-3">Head</div>
                <div className="font-mono text-xs text-fg-2">{short(check.head)}</div>
              </div>
              {page && page.entries.length > 1 && <ChainLinks entries={page.entries} brokenAt={check.ok ? null : check.broken_at} />}
            </section>
          )}

          <div className="flex items-center gap-3">
            <ToggleGroup type="single" size="sm" variant="outline" value={filter} onValueChange={(v) => v && setFilter(v as Filter)} aria-label="Filter entries">
              <ToggleGroupItem value="all" className="h-7 px-2.5 text-xs">All</ToggleGroupItem>
              <ToggleGroupItem value="decisions" className="h-7 px-2.5 text-xs">Decisions</ToggleGroupItem>
              <ToggleGroupItem value="events" className="h-7 px-2.5 text-xs">Shop events</ToggleGroupItem>
              <ToggleGroupItem value="policy" className="h-7 px-2.5 text-xs">Policy</ToggleGroupItem>
            </ToggleGroup>
            <label className="ml-auto flex h-8 w-72 items-center gap-2 rounded-md border border-border bg-background px-2.5 focus-within:ring-2 focus-within:ring-ring">
              <MagnifyingGlassIcon className="size-4 text-fg-3" />
              <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search RO, person or reason" className="min-w-0 flex-1 bg-transparent text-sm outline-none placeholder:text-fg-4" />
            </label>
          </div>

          <div className="overflow-hidden rounded-lg border border-border bg-surface">
            <table className="w-full table-fixed text-left text-xs">
              <thead className="border-b border-border bg-surface-2/60 text-2xs tracking-wide text-fg-3 uppercase">
                <tr>
                  <th className="w-16 px-4 py-2 font-medium">#</th>
                  <th className="w-20 py-2 font-medium">Time</th>
                  <th className="w-44 py-2 font-medium">Who</th>
                  <th className="py-2 font-medium">What happened</th>
                  <th className="w-36 py-2 pr-4 text-right font-medium">Hash</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {isLoading &&
                  Array.from({ length: 8 }, (_, i) => (
                    <tr key={i}>
                      <td colSpan={5} className="px-4 py-2.5">
                        <Skeleton className="h-4 w-full" />
                      </td>
                    </tr>
                  ))}
                {rows.map((e) => {
                  const action = e.action_id ? byAction.get(e.action_id) : undefined
                  const broken = check && !check.ok && check.broken_at === e.seq
                  const expanded = open === e.seq
                  return (
                    <Fragment key={e.seq}>
                      <tr className={cn("cursor-pointer transition-colors hover:bg-surface-2/60", broken && "bg-danger-soft/50", expanded && "bg-surface-2/40")} onClick={() => setOpen(expanded ? null : e.seq)}>
                        <td className="px-4 py-2.5 font-mono text-fg-3 tabular">
                          <button
                            type="button"
                            aria-expanded={expanded}
                            aria-controls={`audit-${e.seq}`}
                            aria-label={`Entry ${e.seq}: ${e.summary}. ${expanded ? "Hide" : "Show"} details`}
                            onClick={(ev) => {
                              ev.stopPropagation()
                              setOpen(expanded ? null : e.seq)
                            }}
                            className="flex items-center gap-1 rounded-xs focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
                          >
                            <CaretRightIcon className={cn("size-3 transition-transform", expanded && "rotate-90")} />
                            {e.seq}
                          </button>
                        </td>
                        <td className="py-2.5 font-mono whitespace-nowrap text-fg-2 tabular">{fmtClock(e.t)}</td>
                        <td className="truncate py-2.5 pr-3">
                          {e.actor.startsWith("PartsPilot") || e.actor.startsWith("Dispatcher agent") ? (
                            <AiAttribution>{e.actor.replace(" (auto)", " · auto")}</AiAttribution>
                          ) : (
                            <span className="text-foreground">{e.actor}</span>
                          )}
                        </td>
                        <td className="py-2.5 pr-3">
                          <span className="flex min-w-0 items-center gap-2">
                            <Badge variant={kindTone(e.kind)} className="shrink-0">
                              {kindLabel(e.kind)}
                            </Badge>
                            <span className="truncate text-foreground">{e.summary}</span>
                          </span>
                          {e.rationale && <span className="mt-0.5 block truncate text-fg-3">{e.rationale}</span>}
                        </td>
                        <td className={cn("py-2.5 pr-4 text-right font-mono tabular", broken ? "text-danger" : "text-fg-3")}>{short(e.hash)}</td>
                      </tr>
                      {expanded && (
                        <tr id={`audit-${e.seq}`} className="bg-surface-2/40">
                          <td />
                          <td colSpan={4} className="pr-4 pb-3">
                            <dl className="grid grid-cols-[120px_1fr] gap-x-3 gap-y-1 font-mono text-2xs text-fg-3">
                              <dt>kind</dt>
                              <dd className="text-fg-2">{e.kind}</dd>
                              <dt>previous hash</dt>
                              <dd className="break-all text-fg-2">{e.prev_hash}</dd>
                              <dt>this entry</dt>
                              <dd className="break-all text-fg-2">{e.hash}</dd>
                              <dt>payload digest</dt>
                              <dd className="break-all text-fg-2">{e.data_hash}</dd>
                            </dl>
                            <div className="mt-2 flex items-center gap-2">
                              {e.ro_id && (
                                <Button
                                  size="xs"
                                  variant="outline"
                                  onClick={(ev) => {
                                    ev.stopPropagation()
                                    setViewStore(e.store_id ?? storeId)
                                    navigate(`/app/control-tower?ro=${e.ro_id}`)
                                  }}
                                >
                                  Open the repair order
                                </Button>
                              )}
                            </div>
                            {action && (
                              <ul className="mt-2 rounded-md border border-border bg-surface px-3" onClick={(ev) => ev.stopPropagation()}>
                                <ActionRow action={action} canUndo={canDecide(action)} compact />
                              </ul>
                            )}
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  )
                })}
              </tbody>
            </table>
            {!isLoading && rows.length === 0 && (
              <EmptyState icon={<FingerprintIcon />} title="No matching entries" className="py-10">
                Try another filter or search.
              </EmptyState>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
