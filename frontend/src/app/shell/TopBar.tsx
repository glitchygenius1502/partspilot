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
import { AgentsButton } from "@/app/shell/AgentsPanel"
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
  live: { label: "Connected", tone: "ok", detail: "Receiving events in real time" },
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
      <DropdownMenuTrigger className="group flex h-8 shrink-0 items-center gap-2 rounded-md px-2 text-sm whitespace-nowrap outline-none hover:bg-surface-2 focus-visible:ring-2 focus-visible:ring-ring">
        <span className="hidden text-fg-3 @[1080px]:inline">Summit Auto Group</span>
        <span className="hidden text-fg-4 @[1080px]:inline">/</span>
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
        <div className="flex h-8 shrink-0 items-center gap-2 px-1.5 text-xs whitespace-nowrap text-fg-3" role="status" aria-live="polite">
          <StatusDot tone={meta.tone} pulse={status === "live"} />
          <span className="hidden @[820px]:inline">{meta.label}</span>
        </div>
      </TooltipTrigger>
      <TooltipContent>{meta.detail}</TooltipContent>
    </Tooltip>
  )
}

export function TopBar() {
  const setCommandOpen = useUi((s) => s.setCommandOpen)

  return (
    <header className="@container relative z-10 flex h-12 shrink-0 items-center gap-3 border-b border-[var(--glass-line)] bg-surface/80 px-3 backdrop-blur-xl max-[560px]:h-auto max-[560px]:flex-wrap max-[560px]:gap-1.5 max-[560px]:px-2 max-[560px]:py-1.5">
      <StoreSwitcher />
      {/* On a phone the clock and Ask wrap to a second row, so every control stays on screen. */}
      <div className="flex flex-1 justify-center max-[560px]:order-last max-[560px]:justify-start">
        <ClockControl />
      </div>
      <LiveIndicator />
      <AgentsButton />
      <Notifications />
      <HelpMenu />
      <button
        type="button"
        onClick={() => setCommandOpen(true)}
        aria-label="Search or run a command"
        data-tour="search"
        className="flex h-8 shrink-0 items-center gap-2 rounded-md border border-border bg-background px-2.5 text-sm whitespace-nowrap text-fg-3 transition-colors hover:border-border-strong hover:text-fg-2 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none @[960px]:w-52"
      >
        <MagnifyingGlassIcon className="size-4" />
        <span className="hidden flex-1 text-left @[960px]:inline">Jump to or run…</span>
        <Kbd className="hidden @[640px]:inline-flex">⌘K</Kbd>
      </button>
      <Button
        variant="outline"
        size="sm"
        data-tour="ask"
        className="ring-ai shrink-0 gap-2 border-transparent transition-shadow hover:shadow-[0_0_24px_-8px_var(--ai-2)] max-[560px]:order-last"
        onClick={() => useAgent.getState().toggle()}
        aria-keyshortcuts="Meta+J"
        aria-label="Ask PartsPilot"
      >
        <AiMark className="size-3.5" />
        <span className="hidden @[640px]:inline">Ask PartsPilot</span>
      </Button>
    </header>
  )
}
