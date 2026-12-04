import { CarIcon, CarProfileIcon, FlaskIcon, MoonIcon, PackageIcon, RobotIcon, SignOutIcon, StorefrontIcon, SunIcon, UserIcon, WrenchIcon } from "@phosphor-icons/react"
import { useQuery } from "@tanstack/react-query"
import { defaultFilter } from "cmdk"
import { useEffect, useState } from "react"
import { useNavigate } from "react-router"

import { NAV } from "@/app/nav"
import {
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
  CommandSeparator,
  CommandShortcut,
} from "@/components/ui/command"
import { ACTION_TYPE } from "@/features/governance/labels"
import { useAgentsPanel, useCanSeeAgents } from "@/lib/agents"
import { api } from "@/lib/api/client"
import type { SearchResults } from "@/lib/api/types"
import { useActions, useOwnStore } from "@/lib/governance"
import { disconnectLive } from "@/lib/live"
import { useStores } from "@/lib/queries"
import { useSession } from "@/lib/session"
import { useTheme } from "@/lib/theme"
import { useBoard } from "@/lib/shop"
import { useUi, useViewStoreId } from "@/lib/ui"

/** Server search hits first (already ranked), then words that start with what you typed ("theme"
 * finds the theme switch before "the agents"), then cmdk's fuzzy match. */
function rank(value: string, search: string, keywords?: string[]): number {
  if (value.startsWith("hit:")) return 1
  const q = search.trim().toLowerCase()
  const hay = ` ${value} ${(keywords ?? []).join(" ")}`.toLowerCase()
  if (q && hay.includes(` ${q}`)) return 0.95
  return defaultFilter(value, search, keywords) * 0.9
}

export function CommandMenu() {
  const open = useUi((s) => s.commandOpen)
  const setOpen = useUi((s) => s.setCommandOpen)
  const setViewStore = useUi((s) => s.setViewStore)
  const navigate = useNavigate()
  const { data: stores } = useStores()
  const resolved = useTheme((s) => s.resolved)
  const toggleTheme = useTheme((s) => s.toggle)
  const clear = useSession((s) => s.clear)
  const storeId = useViewStoreId()
  const { data: board } = useBoard(storeId)
  const ros = (board?.repair_orders ?? []).filter((r) => !["done", "cancelled", "no_show"].includes(r.status))
  const own = useOwnStore()
  const { data: actions } = useActions(own.storeId, own.staff)
  const pending = (actions ?? []).filter((a) => a.status === "pending_approval")
  const [query, setQuery] = useState("")
  const [debounced, setDebounced] = useState("")
  useEffect(() => {
    const id = window.setTimeout(() => setDebounced(query.trim()), 160)
    return () => window.clearTimeout(id)
  }, [query])
  const sid = useSession((s) => s.sessionId)
  const { data: found } = useQuery({
    queryKey: ["search", sid, debounced],
    queryFn: () => api.get<SearchResults>(`/api/search?q=${encodeURIComponent(debounced)}`),
    enabled: open && !!sid && debounced.length >= 2,
    staleTime: 10_000,
  })
  const hits = debounced.length >= 2 ? found : undefined
  // Search results are already ranked by the server: they come first, and the best one is the one
  // Enter opens. Everything else (screens, actions) is filtered and ranked as you type.
  const firstHit = hits
    ? hits.ros[0]
      ? `hit:ro:${hits.ros[0].id}`
      : hits.parts[0]
        ? `hit:part:${hits.parts[0].part_no}`
        : hits.vehicles[0]
          ? `hit:car:${hits.vehicles[0].stock_no}`
          : hits.people[0]
            ? `hit:person:${hits.people[0].id}`
            : undefined
    : undefined
  const [active, setActive] = useState("")
  const [seenHit, setSeenHit] = useState<string | undefined>()
  if (firstHit !== seenHit) {
    setSeenHit(firstHit)
    if (firstHit) setActive(firstHit)
  }

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault()
        setOpen(!useUi.getState().commandOpen)
      }
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [setOpen])

  const canSeeAgents = useCanSeeAgents()
  const canBook = !!own.persona && ["service_manager", "advisor"].includes(own.persona.role)

  const run = (fn: () => void) => () => {
    setOpen(false)
    fn()
  }

  return (
    <CommandDialog
      open={open}
      onOpenChange={setOpen}
      title="Command menu"
      description="Jump anywhere or run an action"
      commandProps={{
        value: active,
        onValueChange: setActive,
        filter: rank,
      }}
    >
      <CommandInput value={query} onValueChange={setQuery} placeholder="Search ROs, parts, people, screens or actions…" />
      <CommandList>
        <CommandEmpty>Nothing matches. Try an RO number, a part number, a name or a screen like "parts".</CommandEmpty>
        {hits && hits.ros.length > 0 && (
          <CommandGroup heading="Repair orders">
            {hits.ros.map((ro) => (
              <CommandItem
                key={ro.id}
                value={`hit:ro:${ro.id}`}
                onSelect={run(() => {
                  setViewStore(ro.store_id)
                  navigate(`/app/control-tower?ro=${ro.id}`)
                })}
              >
                <WrenchIcon />
                <span className="shrink-0 font-mono whitespace-nowrap">RO {ro.number}</span>
                <span className="min-w-0 truncate text-fg-3">
                  {ro.vehicle} · {ro.detail} · {ro.store_name}
                </span>
              </CommandItem>
            ))}
          </CommandGroup>
        )}
        {hits && hits.parts.length > 0 && (
          <CommandGroup heading="Parts · where it is across the network">
            {hits.parts.map((p) => (
              <CommandItem key={p.part_no} value={`hit:part:${p.part_no}`} onSelect={run(() => navigate(`/app/network?part=${encodeURIComponent(p.part_no)}`))}>
                <PackageIcon />
                <span className="shrink-0 font-mono whitespace-nowrap">{p.part_no}</span>
                <span className="min-w-0 truncate text-fg-3">
                  {p.description} · {p.on_hand_here} on hand here
                </span>
              </CommandItem>
            ))}
          </CommandGroup>
        )}
        {hits && hits.vehicles.length > 0 && (
          <CommandGroup heading="Lot · cars for sale and in recon">
            {hits.vehicles.map((v) => (
              <CommandItem
                key={v.stock_no}
                value={`hit:car:${v.stock_no}`}
                onSelect={run(() => navigate(`/app/lot?car=${encodeURIComponent(v.stock_no)}`))}
              >
                <CarIcon />
                <span className="shrink-0 font-mono whitespace-nowrap">{v.stock_no}</span>
                <span className="min-w-0 truncate text-fg-3">
                  {v.label} · {v.color} · {v.place}
                </span>
              </CommandItem>
            ))}
          </CommandGroup>
        )}
        {hits && hits.people.length > 0 && (
          <CommandGroup heading="People">
            {hits.people.map((t) => (
              <CommandItem
                key={t.id}
                value={`hit:person:${t.id}`}
                onSelect={run(() => {
                  setViewStore(t.store_id)
                  navigate("/app/control-tower?tab=technicians")
                })}
              >
                <UserIcon />
                {t.name}
                <span className="min-w-0 truncate text-fg-3">
                  {t.detail} · {t.store_name}
                </span>
              </CommandItem>
            ))}
          </CommandGroup>
        )}
        <CommandGroup heading="Go to">
          {NAV.map((item) => (
            <CommandItem key={item.to} value={`${item.label} ${item.hint}`} onSelect={run(() => navigate(item.to))}>
              <item.icon />
              {item.label}
              <span className="text-fg-3">— {item.hint}</span>
              <CommandShortcut>{item.keys}</CommandShortcut>
            </CommandItem>
          ))}
          <CommandItem value="design lab components" onSelect={run(() => navigate("/lab"))}>
            <FlaskIcon />
            Design lab
          </CommandItem>
        </CommandGroup>
        {(canBook || canSeeAgents) && (
          <CommandGroup heading="Do">
            {canBook && (
              <CommandItem
                value="new walk-in book a visit same day appointment quote"
                onSelect={run(() => {
                  if (own.persona) setViewStore(own.persona.store_id)
                  navigate("/app/control-tower?walkin=1")
                })}
              >
                <CarProfileIcon />
                New walk-in
                <span className="text-fg-3">— quote work, parts and a slot</span>
              </CommandItem>
            )}
            {canSeeAgents && (
              <CommandItem value="agents dispatcher parts comms count what are the agents doing" onSelect={run(() => useAgentsPanel.getState().setOpen(true))}>
                <RobotIcon />
                Agents
                <span className="text-fg-3">— what each agent did, and may do</span>
              </CommandItem>
            )}
          </CommandGroup>
        )}
        {pending.length > 0 && (
          <>
            <CommandSeparator />
            <CommandGroup heading="Waiting for approval">
              {pending.map((a) => {
                const ActionIcon = ACTION_TYPE[a.type].icon
                return (
                  <CommandItem
                    key={a.id}
                    value={`approve ${a.summary} ${a.ro_number ?? ""}`}
                    onSelect={run(() => {
                      setViewStore(a.store_id)
                      navigate(a.ro_id ? `/app/control-tower?ro=${a.ro_id}` : "/app/control-tower")
                    })}
                  >
                    <ActionIcon />
                    <span className="truncate">{a.summary}</span>
                  </CommandItem>
                )
              })}
            </CommandGroup>
          </>
        )}
        {ros.length > 0 && !hits && (
          <>
            <CommandSeparator />
            <CommandGroup heading={`Repair orders · ${board?.store.short_name ?? ""}`}>
              {ros.map((ro) => (
                <CommandItem
                  key={ro.id}
                  value={`RO ${ro.number} ${ro.vehicle_label} ${ro.customer_label} ${ro.lines.map((l) => l.description).join(" ")}`}
                  onSelect={run(() => navigate(`/app/control-tower?ro=${ro.id}`))}
                >
                  <WrenchIcon />
                  <span className="shrink-0 font-mono whitespace-nowrap">RO {ro.number}</span>
                  <span className="min-w-0 truncate text-fg-3">
                    {ro.vehicle_label} · {ro.customer_label}
                  </span>
                </CommandItem>
              ))}
            </CommandGroup>
          </>
        )}
        <CommandSeparator />
        <CommandGroup heading="View store">
          {stores?.filter((s) => s.group_id === "summit").map((s) => (
            <CommandItem key={s.id} value={`store ${s.short_name}`} onSelect={run(() => setViewStore(s.id))}>
              <StorefrontIcon />
              {s.name}
            </CommandItem>
          ))}
        </CommandGroup>
        <CommandSeparator />
        <CommandGroup heading="Preferences">
          <CommandItem value="toggle theme dark light" onSelect={run(toggleTheme)}>
            {resolved === "dark" ? <SunIcon /> : <MoonIcon />}
            Switch to {resolved === "dark" ? "light" : "dark"} theme
          </CommandItem>
          <CommandItem
            value="end session start over"
            onSelect={run(() => {
              disconnectLive()
              clear()
              navigate("/start")
            })}
          >
            <SignOutIcon />
            End session and start over
          </CommandItem>
        </CommandGroup>
      </CommandList>
    </CommandDialog>
  )
}
