import { FlaskIcon, MoonIcon, SignOutIcon, StorefrontIcon, SunIcon, WrenchIcon } from "@phosphor-icons/react"
import { useEffect } from "react"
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
import { useActions, useOwnStore } from "@/lib/governance"
import { disconnectLive } from "@/lib/live"
import { useStores } from "@/lib/queries"
import { useSession } from "@/lib/session"
import { useTheme } from "@/lib/theme"
import { useBoard } from "@/lib/shop"
import { useUi, useViewStoreId } from "@/lib/ui"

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

  const run = (fn: () => void) => () => {
    setOpen(false)
    fn()
  }

  return (
    <CommandDialog open={open} onOpenChange={setOpen} title="Command menu" description="Jump anywhere or run an action">
      <CommandInput placeholder="Type a view, store or action…" />
      <CommandList>
        <CommandEmpty>Nothing matches. Try a view name like "parts".</CommandEmpty>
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
        {ros.length > 0 && (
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
                  <span className="font-mono">RO {ro.number}</span>
                  <span className="truncate text-fg-3">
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
