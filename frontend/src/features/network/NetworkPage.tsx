import { ArrowRightIcon, LeafIcon, LockSimpleIcon, MagnifyingGlassIcon, PackageIcon, TruckIcon } from "@phosphor-icons/react"
import { useQuery } from "@tanstack/react-query"
import { useMemo, useState } from "react"
import { useNavigate, useSearchParams } from "react-router"

import { PageHeader } from "@/components/common/PageHeader"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import { api } from "@/lib/api/client"
import type { MapStore, MapTransfer, NetworkAvailability, NetworkMap } from "@/lib/api/types"
import { useLive } from "@/lib/live"
import { useSession } from "@/lib/session"
import { useNetworkPart } from "@/lib/sourcing"
import { fmtClock } from "@/lib/time"
import { QueryError } from "@/components/common/QueryError"
import { cn } from "@/lib/utils"

/** SVG animations ignore the reduced-motion CSS rule, so they check the preference themselves. */
const CALM = typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches

const W = 1000
const H = 620
const PAD = 90

function useNetworkMap() {
  const sid = useSession((s) => s.sessionId)
  return useQuery({
    queryKey: ["network-map", sid],
    queryFn: () => api.get<NetworkMap>("/api/network/map"),
    enabled: !!sid,
    refetchInterval: 10_000,
  })
}

type Pt = { x: number; y: number }

/**
 * Real bearings, compressed distances: stores are placed by their true direction from your store,
 * at the square root of their true distance, so a sister store 10 miles away doesn't sit on top
 * of you while a partner 28 miles out still reads as far. Then fitted to the canvas.
 */
function project(stores: MapStore[]): Map<string, Pt> {
  const lat0 = stores.reduce((a, s) => a + s.lat, 0) / Math.max(1, stores.length)
  const k = Math.cos((lat0 * Math.PI) / 180)
  const you = stores.find((s) => s.is_you) ?? stores[0]
  if (!you) return new Map()
  const raw = stores.map((s) => {
    const dx = (s.lng - you.lng) * k
    const dy = -(s.lat - you.lat)
    const d = Math.hypot(dx, dy)
    const r = d === 0 ? 0 : Math.pow(d, 0.55)
    return { id: s.id, x: d === 0 ? 0 : (dx / d) * r, y: d === 0 ? 0 : (dy / d) * r }
  })
  const xs = raw.map((p) => p.x)
  const ys = raw.map((p) => p.y)
  const [minX, maxX, minY, maxY] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)]
  const scale = Math.min((W - 2 * PAD) / Math.max(1e-6, maxX - minX), (H - 2 * PAD) / Math.max(1e-6, maxY - minY))
  const offX = (W - (maxX - minX) * scale) / 2
  const offY = (H - (maxY - minY) * scale) / 2
  return new Map(raw.map((p) => [p.id, { x: offX + (p.x - minX) * scale, y: offY + (p.y - minY) * scale }]))
}

/** A gentle arc from a to b (so two-way transfers don't overlap), and a point along it. */
function arc(a: Pt, b: Pt, bow = 0.16) {
  const mx = (a.x + b.x) / 2
  const my = (a.y + b.y) / 2
  const dx = b.x - a.x
  const dy = b.y - a.y
  const c = { x: mx - dy * bow, y: my + dx * bow }
  const at = (t: number): Pt => ({
    x: (1 - t) ** 2 * a.x + 2 * (1 - t) * t * c.x + t ** 2 * b.x,
    y: (1 - t) ** 2 * a.y + 2 * (1 - t) * t * c.y + t ** 2 * b.y,
  })
  return { d: `M ${a.x} ${a.y} Q ${c.x} ${c.y} ${b.x} ${b.y}`, at }
}

function progress(x: MapTransfer, now: number): number {
  if (x.status === "arrived") return 1
  if (x.status !== "dispatched") return 0
  return Math.max(0.04, Math.min(0.96, (now - x.dispatch_at) / Math.max(1, x.ready_p50 - x.dispatch_at)))
}

const STATUS_LABEL: Record<string, string> = {
  requested: "Asked",
  pending_approval: "Waiting for approval",
  approved: "Approved",
  dispatched: "On the way",
  arrived: "Arrived",
}

function Stock({ row }: { row: NetworkAvailability | undefined }) {
  if (!row) return null
  if (!row.visible)
    return (
      <span className="flex items-center gap-1 text-fg-3">
        <LockSimpleIcon className="size-3" /> private
      </span>
    )
  return (
    <span className="font-mono tabular">
      <span className="text-foreground">{row.on_hand}</span>
      <span className="text-fg-3"> on hand</span>
      {row.shareable > 0 && <span className="block text-2xs text-ok">{row.shareable} to spare</span>}
    </span>
  )
}

/** Where every part is across the group and its network partners, and what's moving right now. */
export function NetworkPage() {
  const { data: map, isLoading, isError, error, refetch } = useNetworkMap()
  const clock = useLive((s) => s.clock)
  const [params, setParams] = useSearchParams()
  const navigate = useNavigate()
  const [query, setQuery] = useState("")
  const part = params.get("part") ?? map?.short[0]?.part_no ?? null
  const me = map?.stores.find((s) => s.is_you)
  const { data: stock, isError: unknownPart } = useNetworkPart(part, me?.id ?? "")
  const [hover, setHover] = useState<string | null>(null)
  const pts = useMemo(() => (map ? project(map.stores) : new Map<string, Pt>()), [map])
  const byStore = useMemo(() => new Map((stock ?? []).map((r) => [r.store_id, r])), [stock])
  const now = clock || map?.clock || 0
  const choose = (p: string) =>
    setParams(
      (q) => {
        q.set("part", p)
        return q
      },
      { replace: true }
    )
  const partName = map?.short.find((s) => s.part_no === part)?.description
  const roads = useMemo(() => {
    if (!map || !me) return []
    return map.stores.filter((s) => !s.is_you).map((s) => ({ s, a: pts.get(me.id)!, b: pts.get(s.id)! }))
  }, [map, me, pts])

  return (
    <div className="flex h-full min-h-0 flex-col">
      <PageHeader title="Network" meta="Your group and opt-in Tekion network partners · live transfers" />
      <div className="grid min-h-0 flex-1 grid-cols-1 lg:grid-cols-[minmax(0,1fr)_360px]">
        <section className="relative min-h-[420px] overflow-hidden border-b border-border bg-background lg:border-r lg:border-b-0" aria-label="Map">
          {isError ? (
            <QueryError what="the network map" error={error} onRetry={() => void refetch()} className="absolute inset-0" />
          ) : isLoading || !map ? (
            <Skeleton className="absolute inset-6 rounded-xl" />
          ) : (
            <svg
              viewBox={`0 0 ${W} ${H}`}
              className="absolute inset-0 size-full"
              role="img"
              aria-label={`Map of ${map.stores.length} stores with ${map.transfers.length} transfers in progress`}
            >
              <defs>
                <pattern id="dots" width="22" height="22" patternUnits="userSpaceOnUse">
                  <circle cx="1" cy="1" r="1" fill="var(--border-strong)" />
                </pattern>
              <radialGradient id="node-halo">
                  <stop offset="0%" stopColor="var(--brand)" stopOpacity="0.35" />
                  <stop offset="100%" stopColor="var(--brand)" stopOpacity="0" />
                </radialGradient>
              </defs>
              <rect width={W} height={H} fill="url(#dots)" opacity="0.55" />
              {/* Roads from your store, with driving distance */}
              {roads.map(({ s, a, b }) => {
                const r = arc(a, b, s.distance_mi > 20 ? 0.16 : 0.04) // far roads bow around nearer stores
                const at = r.at(0.42)
                const len = Math.hypot(b.x - a.x, b.y - a.y) || 1
                const nx = -(b.y - a.y) / len // label sits beside the road, not on a store
                const ny = (b.x - a.x) / len
                return (
                  <g key={s.id}>
                    <path d={r.d} fill="none" stroke="var(--border-strong)" strokeWidth={1.25} />
                    <text x={at.x + nx * 12} y={at.y + ny * 12 + 4} textAnchor="middle" className="fill-fg-4 font-mono text-[11px] tabular">
                      {s.distance_mi.toFixed(0)} mi
                    </text>
                  </g>
                )
              })}
              {/* Transfers */}
              {map.transfers.map((x) => {
                const a = pts.get(x.from_store)
                const b = pts.get(x.to_store)
                if (!a || !b) return null
                const r = arc(a, b)
                const p = progress(x, now)
                const dot = r.at(p)
                const moving = x.status === "dispatched"
                const waiting = x.status === "pending_approval" || x.status === "requested"
                const color = x.status === "arrived" ? "var(--ok)" : waiting ? "var(--warn)" : "var(--ai-1)"
                return (
                  <g key={x.id}>
                    <path
                      d={r.d}
                      fill="none"
                      stroke={color}
                      strokeWidth={2}
                      strokeLinecap="round"
                      strokeDasharray={moving ? "6 6" : waiting ? "2 6" : undefined}
                      className={cn(moving && "animate-[dash_1.2s_linear_infinite] motion-reduce:animate-none")}
                      opacity={x.status === "arrived" ? 0.5 : 0.95}
                    />
                    {(moving || x.status === "arrived") && (
                      <circle cx={dot.x} cy={dot.y} r={5.5} fill={color} stroke="var(--background)" strokeWidth={2}>
                        <title>{`${x.description} for RO ${x.ro_number}`}</title>
                      </circle>
                    )}
                    {(() => {
                      const m = r.at(0.5)
                      const len = Math.hypot(b.x - a.x, b.y - a.y) || 1
                      const nx = -(b.y - a.y) / len // outside the arc's bow, away from the roads
                      const ny = (b.x - a.x) / len
                      return (
                        <text x={m.x + nx * 16} y={m.y + ny * 16 + 4} textAnchor={nx < 0 ? "end" : "start"} className="fill-fg-2 text-[11px] font-medium">
                          {x.description.split(" ").slice(0, 3).join(" ")} · RO {x.ro_number} · {fmtClock(x.ready_p50)}
                        </text>
                      )
                    })()}
                  </g>
                )
              })}
              {/* Stores */}
              {map.stores.map((s) => {
                const p = pts.get(s.id)!
                const row = byStore.get(s.id)
                const has = row?.visible && (s.is_you ? row.on_hand > 0 : row.shareable > 0)
                return (
                  <g
                    key={s.id}
                    transform={`translate(${p.x} ${p.y})`}
                    onMouseEnter={() => setHover(s.id)}
                    onMouseLeave={() => setHover(null)}
                    className="cursor-default"
                  >
                    {/* a soft halo for the group's stores; yours breathes */}
                    {s.in_group && <circle r={s.is_you ? 30 : 20} fill="url(#node-halo)" />}
                    {s.is_you && !CALM && (
                      <circle r={16} fill="none" stroke="var(--brand)" strokeOpacity={0.5} strokeWidth={1.5}>
                        <animate attributeName="r" values="14;26;14" dur="3.2s" repeatCount="indefinite" />
                        <animate attributeName="stroke-opacity" values="0.55;0;0.55" dur="3.2s" repeatCount="indefinite" />
                      </circle>
                    )}
                    <circle
                      r={s.is_you ? 11 : 9}
                      fill={s.in_group ? "var(--brand)" : "var(--surface)"}
                      stroke={s.in_group ? "var(--background)" : "var(--fg-2)"}
                      strokeWidth={s.in_group ? 2.5 : 1.75}
                    />
                    {part && row && (
                      <circle r={4} cx={10} cy={-10} fill={!row.visible ? "var(--fg-4)" : has ? "var(--ok)" : "var(--surface-3)"} stroke="var(--background)" strokeWidth={1.5} />
                    )}
                    {(() => {
                      // Text goes on the side away from the road that arrives here.
                      const you = me ? pts.get(me.id) : undefined
                      const above = !s.is_you && !!you && p.y < you.y - 20
                      const ys = above ? { name: -40, city: -26, stock: -58 } : { name: 30, city: 45, stock: 62 }
                      return (
                        <>
                          <text y={ys.name} textAnchor="middle" className="fill-foreground text-[13px] font-semibold">
                            {s.short_name}
                            {s.is_you ? " (you)" : ""}
                          </text>
                          <text y={ys.city} textAnchor="middle" className="fill-fg-3 text-[11px]">
                            {s.in_group ? s.city : `Network partner · ${s.city}`}
                          </text>
                          {part && row && (
                            <text y={ys.stock} textAnchor="middle" className={cn("font-mono text-[11px] tabular", row.visible ? "fill-fg-2" : "fill-fg-4")}>
                              {row.visible ? `${row.on_hand} on hand${!s.is_you && row.shareable ? ` · ${row.shareable} spare` : ""}` : "private"}
                            </text>
                          )}
                        </>
                      )
                    })()}
                    {s.inbound > 0 && (
                      <g transform="translate(36 0)">
                        <rect x={-16} y={-9} width={32} height={18} rx={9} fill="var(--surface-2)" stroke="var(--border)" />
                        <text textAnchor="middle" y={4} className="fill-fg-2 font-mono text-[10px] tabular">
                          {s.inbound}↓
                        </text>
                      </g>
                    )}
                  </g>
                )
              })}
            </svg>
          )}
          {hover && map && pts.get(hover) && (
            <div
              className="pointer-events-none absolute z-10 w-56 -translate-x-1/2 rounded-md border border-border bg-surface-raised px-3 py-2 text-xs shadow-float"
              style={{ left: `${(pts.get(hover)!.x / W) * 100}%`, top: `calc(${(pts.get(hover)!.y / H) * 100}% + 56px)` }}
            >
              {(() => {
                const s = map.stores.find((x) => x.id === hover)!
                return (
                  <>
                    <div className="font-medium text-foreground">{s.name}</div>
                    <div className="text-fg-3">
                      {s.is_you ? "Your store" : `${s.distance_mi.toFixed(1)} mi by road`} · {s.in_group ? "Summit Auto Group" : "Tekion network partner"}
                    </div>
                    {part && <div className="mt-1"><Stock row={byStore.get(s.id)} /></div>}
                    {s.inbound > 0 && (
                      <div className="mt-1 text-fg-2">
                        {s.inbound} vendor deliver{s.inbound === 1 ? "y" : "ies"} on the way{s.next_delivery != null ? `, next ${fmtClock(s.next_delivery)}` : ""}
                      </div>
                    )}
                    {!s.shares && <div className="mt-1 text-fg-3">Doesn't share stock with you</div>}
                  </>
                )
              })()}
            </div>
          )}
          <div className="absolute bottom-3 left-3 flex flex-wrap items-center gap-x-4 gap-y-1 rounded-md border border-border bg-surface/90 px-3 py-2 text-2xs text-fg-2 backdrop-blur">
            <span className="flex items-center gap-1.5"><span className="size-2.5 rounded-full bg-brand" /> Group store</span>
            <span className="flex items-center gap-1.5"><span className="size-2.5 rounded-full border-[1.5px] border-fg-2" /> Network partner</span>
            <span className="flex items-center gap-1.5"><span className="h-0.5 w-4 rounded bg-ai-1" /> Transfer on the way</span>
            <span className="flex items-center gap-1.5"><span className="h-0.5 w-4 rounded bg-warn" /> Waiting for approval</span>
            <span className="flex items-center gap-1.5"><span className="size-2 rounded-full bg-ok" /> Has it to spare</span>
          </div>
        </section>

        <aside className="min-h-0 space-y-6 overflow-auto bg-surface p-5" aria-label="Details">
          <section>
            <h2 className="mb-2 text-2xs font-medium tracking-wide text-fg-3 uppercase">Find a part</h2>
            <form
              onSubmit={(e) => {
                e.preventDefault()
                if (query.trim()) choose(query.trim().toUpperCase())
              }}
              className="relative"
            >
              <MagnifyingGlassIcon className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-fg-3" />
              <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Part number, e.g. 04465-06135" className="pl-8 font-mono" aria-label="Part number" />
            </form>
            {map && map.short.length > 0 && (
              <div className="mt-3">
                <p className="mb-1.5 text-xs text-fg-3">Short right now in the group</p>
                <div className="flex flex-wrap gap-1.5">
                  {map.short.map((s) => (
                    <button
                      key={s.part_no}
                      type="button"
                      onClick={() => choose(s.part_no)}
                      aria-pressed={part === s.part_no}
                      className={cn(
                        "rounded-full border px-2.5 py-1 text-xs transition-colors",
                        part === s.part_no ? "border-brand bg-brand/10 text-foreground" : "border-border-strong text-fg-2 hover:text-foreground"
                      )}
                    >
                      {s.description} <span className="text-fg-3">· RO {s.ro_number}</span>
                    </button>
                  ))}
                </div>
              </div>
            )}
          </section>

          {part && unknownPart && <p className="text-sm text-fg-3">No part numbered {part} in the catalog.</p>}
          {part && !unknownPart && (
            <section>
              <h2 className="mb-1 flex min-w-0 flex-wrap items-center gap-1.5 text-sm font-semibold break-all text-foreground">
                <PackageIcon className="size-4 text-fg-3" /> {partName ?? "Part"} <span className="font-mono text-xs font-normal text-fg-3">{part}</span>
              </h2>
              <table className="w-full text-sm">
                <caption className="sr-only">Stock of {part} by store</caption>
                <thead>
                  <tr className="text-left text-2xs text-fg-3 uppercase">
                    <th className="py-1.5 font-medium">Store</th>
                    <th className="py-1.5 text-right font-medium">Miles</th>
                    <th className="py-1.5 text-right font-medium">Stock</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {(stock ?? []).map((r) => (
                    <tr key={r.store_id}>
                      <td className="py-2 text-foreground">{r.store_name.replace("Summit Auto ", "")}</td>
                      <td className="py-2 pr-6 text-right font-mono text-fg-3 tabular">{r.distance_mi ? r.distance_mi.toFixed(1) : "—"}</td>
                      <td className="py-2 text-right text-xs">
                        <Stock row={r} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {(() => {
                // Stock moves for a car: the jobs waiting on this part are where to act on it.
                const waiting = (map?.short ?? []).filter((s) => s.part_no === part && s.store_id === me?.id)
                return waiting.length ? (
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {waiting.map((s) => (
                      <Button key={s.ro_id} size="xs" variant="outline" onClick={() => navigate(`/app/control-tower?ro=${s.ro_id}`)}>
                        <TruckIcon /> Source it for RO {s.ro_number}
                      </Button>
                    ))}
                  </div>
                ) : (
                  <p className="mt-2 text-xs text-fg-3">Transfers and orders start from the repair order that needs the part.</p>
                )
              })()}
            </section>
          )}

          {map && map.consolidation.trips > 0 && (
            <section>
              <h2 className="mb-2 flex items-center gap-1.5 text-2xs font-medium tracking-wide text-fg-3 uppercase">
                <LeafIcon className="size-4" /> Trips today
              </h2>
              <p className="text-sm text-foreground">
                {map.consolidation.trips} trip{map.consolidation.trips === 1 ? "" : "s"} carry {map.consolidation.transfers} transfer
                {map.consolidation.transfers === 1 ? "" : "s"} · {map.consolidation.miles.toFixed(0)} mi
              </p>
              <p className="mt-0.5 text-xs text-fg-3">
                {map.consolidation.miles_saved > 0
                  ? `Riding together saved ${map.consolidation.miles_saved.toFixed(0)} mi and ${map.consolidation.co2_kg_saved.toFixed(1)} kg of CO₂ versus a trip each.`
                  : "Transfers on the same route and run share one trip; none have doubled up yet today."}
              </p>
              <ul className="mt-2 space-y-1">
                {map.trips.map((tr) => (
                  <li key={`${tr.from_store}-${tr.to_store}-${tr.dispatch_at}`} className="flex items-center gap-1.5 text-xs text-fg-2">
                    <span className="font-mono text-fg-3 tabular">{fmtClock(tr.dispatch_at)}</span>
                    {map.stores.find((x) => x.id === tr.from_store)?.short_name}
                    <ArrowRightIcon className="size-3 text-fg-3" />
                    {map.stores.find((x) => x.id === tr.to_store)?.short_name}
                    <span className="ml-auto text-fg-3">
                      {tr.method.replace("_", " ")} · RO {tr.ro_numbers.join(", ")}
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          )}

          <section>
            <h2 className="mb-2 flex items-center gap-1.5 text-2xs font-medium tracking-wide text-fg-3 uppercase">
              <TruckIcon className="size-4" /> Moving now
            </h2>
            {!map || map.transfers.length === 0 ? (
              <p className="text-sm text-fg-3">No transfers in progress. When PartsPilot borrows a part from a sister store, it shows up here and on the map.</p>
            ) : (
              <ul className="space-y-2">
                {map.transfers.map((x) => {
                  const from = map.stores.find((s) => s.id === x.from_store)?.short_name
                  const to = map.stores.find((s) => s.id === x.to_store)?.short_name
                  return (
                    <li key={x.id} className="rounded-lg border border-border px-3 py-2">
                      <div className="flex items-center gap-1.5 text-sm text-foreground">
                        {from} <ArrowRightIcon className="size-3.5 text-fg-3" /> {to}
                        <span className="ml-auto font-mono text-xs text-fg-2 tabular">{fmtClock(x.ready_p50)}</span>
                      </div>
                      <div className="mt-0.5 flex items-center justify-between gap-2 text-xs text-fg-3">
                        <span className="truncate">
                          {x.qty} × {x.description} · RO {x.ro_number}
                        </span>
                        <span className={cn("shrink-0", x.status === "dispatched" ? "text-ai-1" : x.status === "arrived" ? "text-ok" : "text-warn")}>
                          {STATUS_LABEL[x.status] ?? x.status}
                        </span>
                      </div>
                    </li>
                  )
                })}
              </ul>
            )}
          </section>
        </aside>
      </div>
    </div>
  )
}
