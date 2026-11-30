import { CheckIcon, EyeSlashIcon, MagnifyingGlassIcon, PackageIcon, TruckIcon, XIcon } from "@phosphor-icons/react"
import { useMemo, useState } from "react"
import { toast } from "sonner"

import { AiAttribution } from "@/components/brand/AiMark"
import { EmptyState } from "@/components/common/EmptyState"
import { PageHeader } from "@/components/common/PageHeader"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { CountTask } from "@/features/governance/CountTask"
import { AgentConversation } from "@/features/sourcing/AgentConversation"
import { useShelfChecks } from "@/lib/governance"
import { ApiError } from "@/lib/api/client"
import type { TransferRequest } from "@/lib/api/types"
import { whenDone } from "@/lib/mutation"
import { useStores } from "@/lib/queries"
import { useSession } from "@/lib/session"
import { useDecideTransfer, useNetworkPart, useOrders, useTransfers } from "@/lib/sourcing"
import { fmtClock, usd2 } from "@/lib/time"
import { useViewStoreId } from "@/lib/ui"
import { cn } from "@/lib/utils"

function Kpi({ label, value, tone }: { label: string; value: number; tone?: "warn" | "info" }) {
  return (
    <div className="flex min-w-[150px] flex-col border-r border-border px-5 py-2.5">
      <span className="text-2xs font-medium tracking-wide text-fg-3 uppercase">{label}</span>
      <span className={cn("font-mono text-lg font-medium tabular", value && tone === "warn" ? "text-warn" : value && tone === "info" ? "text-info" : "text-foreground")}>
        {value}
      </span>
    </div>
  )
}

function SupplyCard({ x, names, canDecide }: { x: TransferRequest; names: Record<string, string>; canDecide: boolean }) {
  const decide = useDecideTransfer()
  const pending = x.status === "pending_approval"
  const agentView = [...x.messages].reverse().find((m) => m.store_id === x.from_store && m.actor === "agent")
  const value = x.qty * x.unit_cost
  const act = (decision: "approve" | "decline") =>
    whenDone(
      decide.mutateAsync({ id: x.id, decision }),
      () => toast.success(decision === "approve" ? `Approved for ${names[x.to_store]}` : "Declined", { description: `${x.qty} × ${x.part_no} · RO ${x.ro_number}` }),
      (e) => toast.error("Couldn't record that", { description: e instanceof ApiError ? e.detail : undefined })
    )
  return (
    <li className={cn("rounded-lg border bg-surface", pending ? "border-warn/50" : "border-border")}>
      <div className="flex items-start gap-3 px-4 pt-3.5">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <span className="text-sm font-medium text-foreground">
              {names[x.to_store] ?? x.to_store} needs {x.qty || x.qty_requested} × {x.description.toLowerCase()}
            </span>
          </div>
          <div className="mt-0.5 text-xs text-fg-3">
            <span className="font-mono">{x.part_no}</span> · for RO {x.ro_number} · asked {x.qty_requested}, offering {x.qty} ·{" "}
            <span className="font-mono tabular">{usd2.format(value)}</span>
          </div>
        </div>
        <span className="font-mono text-2xs text-fg-3 tabular">{fmtClock(x.created_at)}</span>
      </div>
      {agentView && (
        <div className="mx-4 mt-2.5 rounded-md bg-surface-2 px-3 py-2 text-xs text-fg-2">
          <AiAttribution className="mr-1.5 align-[-3px]">{names[x.from_store]} agent</AiAttribution>
          {agentView.text}
        </div>
      )}
      {pending && (
        <div className="flex items-center gap-2 px-4 pt-3">
          <Button size="sm" disabled={!canDecide || decide.isPending} onClick={() => act("approve")}>
            <CheckIcon /> Approve and send
          </Button>
          <Button size="sm" variant="ghost" disabled={!canDecide || decide.isPending} onClick={() => act("decline")}>
            <XIcon /> Decline
          </Button>
          {!canDecide && <span className="text-2xs text-fg-3">Only this store's parts or service manager can decide.</span>}
        </div>
      )}
      <div className="p-4 pt-3">
        <AgentConversation xfer={x} storeNames={names} viewerStore={x.from_store} />
      </div>
    </li>
  )
}

function NetworkLookup({ storeId, suggestions }: { storeId: string; suggestions: string[] }) {
  const [query, setQuery] = useState(suggestions[0] ?? "")
  const [part, setPart] = useState<string | null>(suggestions[0] ?? null)
  const { data, isFetching, isError } = useNetworkPart(part, storeId)
  return (
    <section className="rounded-lg border border-border bg-surface">
      <header className="flex items-center justify-between border-b border-border px-4 py-2.5">
        <span className="text-2xs font-medium tracking-wide text-fg-3 uppercase">Network stock</span>
        <span className="text-2xs text-fg-3">group + opt-in partners</span>
      </header>
      <form
        className="flex gap-2 px-4 pt-3"
        onSubmit={(e) => {
          e.preventDefault()
          setPart(query.trim().toUpperCase() || null)
        }}
      >
        <div className="relative flex-1">
          <MagnifyingGlassIcon className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-fg-3" />
          <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Part number, e.g. 04465-06135" className="pl-8 font-mono" aria-label="Part number" />
        </div>
        <Button type="submit" variant="outline" size="default">
          Look up
        </Button>
      </form>
      {suggestions.length > 0 && (
        <div className="flex flex-wrap gap-1.5 px-4 pt-2">
          {suggestions.map((s) => (
            <button key={s} type="button" onClick={() => (setQuery(s), setPart(s))} className="rounded-xs border border-border px-1.5 py-0.5 font-mono text-2xs text-fg-2 hover:border-brand/60">
              {s}
            </button>
          ))}
        </div>
      )}
      <div className="px-2 pt-2 pb-2">
        {isFetching && <Skeleton className="m-2 h-24" />}
        {isError && <p className="px-2 py-3 text-xs text-fg-3">No part with that number in the catalog.</p>}
        {data && !isFetching && (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Store</TableHead>
                <TableHead className="text-right">Miles</TableHead>
                <TableHead className="text-right">On hand</TableHead>
                <TableHead className="text-right">Can share</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.map((r) => (
                <TableRow key={r.store_id}>
                  <TableCell>
                    <div className="flex items-center gap-1.5">
                      <span className={cn("text-sm", r.store_id === storeId ? "font-medium text-foreground" : "text-fg-2")}>{r.store_name}</span>
                      {r.group_id !== "summit" && <Badge variant="brand">network</Badge>}
                    </div>
                  </TableCell>
                  <TableCell className="text-right font-mono text-xs tabular">{r.store_id === storeId ? "—" : r.distance_mi.toFixed(0)}</TableCell>
                  <TableCell className="text-right font-mono text-xs tabular">
                    {r.visible ? r.on_hand : <EyeSlashIcon className="ml-auto size-3.5 text-fg-4" aria-label="Not shared with you" />}
                  </TableCell>
                  <TableCell className={cn("text-right font-mono text-xs tabular", r.shareable ? "text-ok" : "text-fg-4")}>{r.visible && r.store_id !== storeId ? r.shareable : "—"}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </div>
    </section>
  )
}

export function PartsDeskPage() {
  const storeId = useViewStoreId()
  const persona = useSession((s) => s.persona)
  const { data: stores } = useStores()
  const { data: book, isLoading } = useTransfers(storeId)
  const { data: orders } = useOrders(storeId)
  const names = useMemo(() => Object.fromEntries((stores ?? []).map((s) => [s.id, s.short_name])), [stores])
  const store = stores?.find((s) => s.id === storeId)
  const canDecide = !!persona && persona.store_id === storeId && ["parts_manager", "service_manager"].includes(persona.role)
  const ownStore = !!persona && persona.store_id === storeId && ["parts_manager", "service_manager", "advisor"].includes(persona.role)
  const { data: checks } = useShelfChecks(storeId, ownStore)
  const openChecks = (checks ?? []).filter((c) => c.status === "open")

  const supplying = book?.supplying ?? []
  const receiving = book?.receiving ?? []
  const waiting = supplying.filter((x) => x.status === "pending_approval")
  const outbound = supplying.filter((x) => ["approved", "dispatched"].includes(x.status))
  const inbound = receiving.filter((x) => ["pending_approval", "approved", "dispatched"].includes(x.status))
  const suggestions = [...new Set([...supplying, ...receiving].map((x) => x.part_no))].slice(0, 4)

  return (
    <div className="flex h-full min-h-0 flex-col">
      <PageHeader title="Parts Desk" meta={store ? `${store.short_name} · transfers, orders and network stock` : undefined} />
      <div className="flex shrink-0 border-b border-border bg-surface">
        <Kpi label="Waiting on you" value={waiting.length} tone="warn" />
        <Kpi label="Going out" value={outbound.length} tone="info" />
        <Kpi label="Coming in" value={inbound.length} tone="info" />
        <Kpi label="Vendor orders today" value={orders?.length ?? 0} />
        {ownStore && <Kpi label="Bins to count" value={openChecks.length} tone="warn" />}
      </div>
      <div className="grid min-h-0 flex-1 grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)] gap-5 overflow-auto p-5">
        <section data-tour="requests" aria-label="Requests from other stores" className="min-w-0">
          <h2 className="mb-3 text-2xs font-medium tracking-wide text-fg-3 uppercase">Requests from other stores</h2>
          {isLoading && <Skeleton className="h-48 rounded-lg" />}
          {!isLoading && supplying.length === 0 && (
            <div className="rounded-lg border border-dashed border-border-strong">
              <EmptyState icon={<PackageIcon />} title="No requests yet">
                When another store's PartsPilot asks for your stock, it lands here with this store's agent's recommendation.
              </EmptyState>
            </div>
          )}
          <ul className="space-y-3">
            {[...waiting, ...supplying.filter((x) => x.status !== "pending_approval")].map((x) => (
              <SupplyCard key={x.id} x={x} names={names} canDecide={canDecide} />
            ))}
          </ul>
        </section>
        <div className="min-w-0 space-y-5">
          {ownStore && (checks ?? []).length > 0 && (
            <section data-tour="counts" className="rounded-lg border border-border bg-surface" aria-label="Shelf counts">
              <header className="flex items-center justify-between border-b border-border px-4 py-2.5">
                <span className="text-2xs font-medium tracking-wide text-fg-3 uppercase">Shelf counts</span>
                <span className="text-2xs text-fg-3">The system's count is stale; a quick look avoids a surprise at the bay</span>
              </header>
              <div className="space-y-2 p-3">
                {(checks ?? []).slice(0, 6).map((c) => (
                  <CountTask key={c.id} check={c} canCount={ownStore} showRo />
                ))}
              </div>
            </section>
          )}
          <NetworkLookup key={storeId} storeId={storeId} suggestions={suggestions} />
          <section className="rounded-lg border border-border bg-surface">
            <header className="border-b border-border px-4 py-2.5 text-2xs font-medium tracking-wide text-fg-3 uppercase">Our requests and orders</header>
            {receiving.length === 0 && (orders ?? []).length === 0 ? (
              <p className="px-4 py-6 text-center text-xs text-fg-3">Nothing requested or ordered yet today.</p>
            ) : (
              <ul className="divide-y divide-border">
                {receiving.map((x) => (
                  <li key={x.id} className="flex items-center gap-2 px-4 py-2.5 text-xs">
                    <TruckIcon className="size-4 text-fg-3" />
                    <span className="text-foreground">{names[x.from_store]}</span>
                    <span className="font-mono text-fg-3">{x.qty || x.qty_requested} × {x.part_no}</span>
                    <span className="text-fg-3">RO {x.ro_number}</span>
                    <Badge variant={x.status === "arrived" ? "ok" : x.status === "declined" ? "danger" : "info"} className="ml-auto">
                      {x.status.replace("_", " ")}
                    </Badge>
                  </li>
                ))}
                {(orders ?? []).map((po) => (
                  <li key={po.id} className="flex items-center gap-2 px-4 py-2.5 text-xs">
                    <PackageIcon className="size-4 text-fg-3" />
                    <span className="text-foreground">{po.vendor_name}</span>
                    <span className="font-mono text-fg-3">{po.qty} × {po.part_no}</span>
                    <span className="ml-auto font-mono text-fg-3 tabular">{fmtClock(po.created_at)}</span>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      </div>
    </div>
  )
}
