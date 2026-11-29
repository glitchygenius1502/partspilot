import { FastForwardIcon, LightningIcon, PauseIcon, PlayIcon } from "@phosphor-icons/react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover"
import { Switch } from "@/components/ui/switch"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { ApiError } from "@/lib/api/client"
import { useLive } from "@/lib/live"
import { useSession } from "@/lib/session"
import { SPEEDS, useClockControl } from "@/lib/sim"
import { fmtClock } from "@/lib/time"
import { cn } from "@/lib/utils"

const CLOSE = 18 * 60 + 30
const JUMPS = [8, 9, 10, 11, 12, 13, 14, 15, 16, 17].map((h) => h * 60)

function speedHelp(speed: number) {
  const perSecond = speed / 60
  return perSecond >= 1 ? `${perSecond} min of shop time each second` : `1 min of shop time every ${Math.round(1 / perSecond)} s`
}

/** The shop clock: pause, speed, skip ahead, and whether surprises happen on their own. */
export function ClockControl() {
  const clock = useLive((s) => s.clock)
  const running = useLive((s) => s.running)
  const speed = useLive((s) => s.speed)
  const pausedFor = useLive((s) => s.pausedFor)
  const disruptions = useLive((s) => s.disruptions)
  const persona = useSession((s) => s.persona)
  const control = useClockControl()
  const canRun = !!persona && persona.role !== "customer"
  const over = clock >= CLOSE
  const send = (body: Parameters<typeof control.mutate>[0]) =>
    control.mutate(body, { onError: (e) => toast.error("The clock didn't move", { description: e instanceof ApiError ? e.detail : undefined }) })

  return (
    <div className="flex h-8 shrink-0 items-center rounded-md border border-border bg-surface-2/60 text-sm whitespace-nowrap" role="group" aria-label="Shop clock" data-tour="clock">
      <button
        type="button"
        disabled={!canRun || over || control.isPending}
        onClick={() => send(running ? { action: "pause" } : { action: "play" })}
        aria-label={running ? "Pause the shop clock" : "Run the shop clock"}
        className="grid size-8 place-items-center rounded-l-md text-fg-2 transition-colors hover:bg-surface-3 hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none disabled:opacity-50"
      >
        {running ? <PauseIcon weight="fill" className="size-3.5" /> : <PlayIcon weight="fill" className="size-3.5 text-ok" />}
      </button>
      <Popover>
        <PopoverTrigger
          className="flex h-8 items-center gap-2 rounded-r-md border-l border-border pr-2.5 pl-2 hover:bg-surface-3 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
          aria-label={`Shop time ${fmtClock(clock)}, ${running ? `running at ${speed}×` : pausedFor ? `paused while ${pausedFor}` : over ? "day over" : "paused"}. Clock settings`}
        >
          <span className="font-mono text-[0.8125rem] font-medium tabular">{fmtClock(clock)}</span>
          <span className={cn("text-xs", running ? "text-ok" : "text-fg-3")}>
            {running ? `${speed}×` : over ? "Closed" : pausedFor ? "Paused for review" : "Paused"}
          </span>
          {disruptions && <LightningIcon weight="fill" className="size-3 text-warn" aria-label="Random disruptions on" />}
        </PopoverTrigger>
        <PopoverContent align="center" className="w-[320px] p-0">
          <div className="border-b border-border px-4 py-3">
            <div className="text-sm font-medium text-foreground">Shop clock</div>
            <p className="mt-0.5 text-xs text-fg-3">
              {pausedFor
                ? `Paused while ${pausedFor}. It picks up again when you apply or discard.`
                : over
                  ? "The day is over. Start a new session for a fresh day."
                  : "Jobs start and finish, parts arrive and PartsPilot reacts as the clock runs."}
            </p>
          </div>
          <div className="space-y-3 px-4 py-3">
            <div className="flex items-center gap-2">
              <Button size="sm" disabled={!canRun || over} onClick={() => send(running ? { action: "pause" } : { action: "play" })}>
                {running ? <PauseIcon weight="fill" /> : <PlayIcon weight="fill" />} {running ? "Pause" : "Run"}
              </Button>
              <Button size="sm" variant="outline" disabled={!canRun || over} onClick={() => send({ action: "step", minutes: 15 })}>
                <FastForwardIcon /> 15 min
              </Button>
              <Button size="sm" variant="outline" disabled={!canRun || over} onClick={() => send({ action: "step", minutes: 60 })}>
                1 hour
              </Button>
            </div>
            <div>
              <div className="mb-1.5 flex items-baseline justify-between text-2xs text-fg-3">
                <span className="font-medium tracking-wide uppercase">Speed</span>
                <span>{speedHelp(speed)}</span>
              </div>
              <ToggleGroup
                type="single"
                size="sm"
                variant="outline"
                value={String(speed)}
                onValueChange={(v) => v && send({ action: "play", speed: Number(v) })}
                disabled={!canRun || over}
                aria-label="Clock speed"
              >
                {SPEEDS.map((s) => (
                  <ToggleGroupItem key={s} value={String(s)} className="h-7 px-2 font-mono text-2xs">
                    {s}×
                  </ToggleGroupItem>
                ))}
              </ToggleGroup>
            </div>
            <div>
              <div className="mb-1.5 text-2xs font-medium tracking-wide text-fg-3 uppercase">Skip ahead to</div>
              <div className="flex flex-wrap gap-1">
                {JUMPS.map((t) => (
                  <button
                    key={t}
                    type="button"
                    disabled={!canRun || t <= clock}
                    onClick={() => send({ action: "jump", to: t })}
                    className="h-6 rounded-sm border border-border px-1.5 font-mono text-2xs text-fg-2 tabular hover:border-border-strong hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none disabled:opacity-35"
                  >
                    {fmtClock(t).replace(":00", "")}
                  </button>
                ))}
              </div>
            </div>
          </div>
          <label className="flex items-start gap-3 border-t border-border px-4 py-3">
            <Switch
              checked={disruptions}
              disabled={!canRun}
              onCheckedChange={(on) => send({ action: "disruptions", on })}
              className="mt-0.5"
              aria-label="Random disruptions"
            />
            <span>
              <span className="block text-sm text-foreground">Random disruptions</span>
              <span className="block text-xs text-fg-3">While the clock runs, something goes wrong about once an hour: a late truck, a no-show, a sick tech.</span>
            </span>
          </label>
        </PopoverContent>
      </Popover>
    </div>
  )
}
