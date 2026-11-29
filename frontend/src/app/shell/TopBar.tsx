import { CaretUpDownIcon, CheckIcon, MagnifyingGlassIcon, StorefrontIcon } from "@phosphor-icons/react"

import { AiMark } from "@/components/brand/AiMark"
import { StatusDot, type Tone } from "@/components/common/StatusDot"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Kbd } from "@/components/ui/kbd"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { ClockControl } from "@/app/shell/ClockControl"
import { HelpMenu } from "@/app/shell/HelpMenu"
import { Notifications } from "@/app/shell/Notifications"
import { useAgent } from "@/lib/agent"
import { useLive, type LiveStatus } from "@/lib/live"
import { useStores } from "@/lib/queries"
import { useUi, useViewStoreId } from "@/lib/ui"

const LIVE: Record<LiveStatus, { label: string; tone: Tone; detail: string }> = {
  idle: { label: "Offline", tone: "neutral", detail: "Not connected" },
  connecting: { label: "Connecting", tone: "warn", detail: "Opening the live feed" },
  live: { label: "Live", tone: "ok", detail: "Receiving events in real time" },
  reconnecting: { label: "Reconnecting", tone: "warn", detail: "Connection dropped, retrying" },
  closed: { label: "Disconnected", tone: "danger", detail: "Session ended. Start a new one." },
}

function StoreSwitcher() {
  const { data: stores } = useStores()
  const storeId = useViewStoreId()
  const setViewStore = useUi((s) => s.setViewStore)
  const current = stores?.find((s) => s.id === storeId)

  return (
    <DropdownMenu>
      <DropdownMenuTrigger className="group flex h-8 items-center gap-2 rounded-md px-2 text-sm outline-none hover:bg-surface-2 focus-visible:ring-2 focus-visible:ring-ring">
        <span className="text-fg-3">Summit Auto Group</span>
        <span className="text-fg-4">/</span>
        <span className="font-medium text-foreground">{current?.short_name ?? "…"}</span>
        <CaretUpDownIcon className="size-3.5 text-fg-3" />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-64">
        <DropdownMenuLabel className="text-2xs font-medium tracking-wide text-fg-3 uppercase">Stores</DropdownMenuLabel>
        {stores?.filter((s) => s.group_id === "summit").map((s) => (
          <DropdownMenuItem key={s.id} onSelect={() => setViewStore(s.id)}>
            <StorefrontIcon />
            <span className="flex-1">
              {s.short_name}
              {s.is_main && <span className="ml-1.5 text-xs text-fg-3">main</span>}
            </span>
            {s.id === storeId && <CheckIcon className="text-brand-ink" />}
          </DropdownMenuItem>
        ))}
        <DropdownMenuSeparator />
        <div className="px-2 py-1.5 text-xs text-fg-3">Austin, TX · 3 stores · opt-in parts network</div>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

function LiveIndicator() {
  const status = useLive((s) => s.status)
  const meta = LIVE[status]
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <div className="flex h-8 items-center gap-2 px-1.5 text-xs text-fg-3" role="status" aria-live="polite">
          <StatusDot tone={meta.tone} pulse={status === "live"} />
          {meta.label}
        </div>
      </TooltipTrigger>
      <TooltipContent>{meta.detail}</TooltipContent>
    </Tooltip>
  )
}

export function TopBar() {
  const setCommandOpen = useUi((s) => s.setCommandOpen)

  return (
    <header className="flex h-12 shrink-0 items-center gap-3 border-b border-border bg-surface px-3">
      <StoreSwitcher />
      <div className="flex flex-1 justify-center">
        <ClockControl />
      </div>
      <LiveIndicator />
      <Notifications />
      <HelpMenu />
      <button
        type="button"
        onClick={() => setCommandOpen(true)}
        className="flex h-8 w-52 items-center gap-2 rounded-md border border-border bg-background px-2.5 text-sm whitespace-nowrap text-fg-3 transition-colors hover:border-border-strong hover:text-fg-2 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
      >
        <MagnifyingGlassIcon className="size-4" />
        <span className="flex-1 text-left">Jump to or run…</span>
        <Kbd>⌘K</Kbd>
      </button>
      <Button
        variant="outline"
        size="sm"
        className="gap-2"
        onClick={() => useAgent.getState().toggle()}
        aria-keyshortcuts="Meta+J"
      >
        <AiMark className="size-3.5" />
        Ask PartsPilot
      </Button>
    </header>
  )
}
