import { CheckIcon, FilmSlateIcon, LightningIcon, PlayIcon } from "@phosphor-icons/react"
import { useState } from "react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { ApiError } from "@/lib/api/client"
import { useRunScriptStep, useScript } from "@/lib/shop"
import { useDisruptions, useInject } from "@/lib/sim"
import { fmtClock } from "@/lib/time"

/** Drive the demo: the day's scripted beats, or a curveball thrown into whatever is happening now. */
export function MomentsMenu() {
  const [open, setOpen] = useState(false)
  const { data: steps } = useScript()
  const { data: menu } = useDisruptions(open)
  const run = useRunScriptStep()
  const inject = useInject()
  const fail = (title: string) => (e: unknown) => toast.error(title, { description: e instanceof ApiError ? e.detail : undefined })

  return (
    <DropdownMenu open={open} onOpenChange={setOpen}>
      <DropdownMenuTrigger asChild>
        <Button data-tour="moments" variant="outline" size="sm" className="gap-1.5">
          <FilmSlateIcon /> Demo moments
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="max-h-[calc(100dvh-120px)] w-[24rem] overflow-auto">
        <DropdownMenuLabel className="text-2xs font-medium tracking-wide text-fg-3 uppercase">The day's story</DropdownMenuLabel>
        {steps?.map((s) => (
          <DropdownMenuItem
            key={s.id}
            disabled={s.done || run.isPending}
            className="items-start gap-3 py-2"
            onSelect={() =>
              run.mutate(s.id, { onSuccess: () => toast(s.label, { description: s.detail }), onError: fail("Couldn't play that moment") })
            }
          >
            <span className="mt-0.5 w-16 shrink-0 font-mono text-xs text-fg-3 tabular">{fmtClock(s.at)}</span>
            <span className="min-w-0 flex-1">
              <span className="block text-sm text-foreground">{s.label}</span>
              <span className="mt-0.5 block text-xs text-fg-3">{s.detail}</span>
            </span>
            {s.done ? <CheckIcon className="mt-0.5 text-ok" /> : <PlayIcon weight="fill" className="mt-1 size-3 text-fg-3" />}
          </DropdownMenuItem>
        ))}
        <DropdownMenuSeparator />
        <DropdownMenuLabel className="text-2xs font-medium tracking-wide text-fg-3 uppercase">Throw a curveball, now</DropdownMenuLabel>
        {(menu ?? []).map((d) => (
          <DropdownMenuItem
            key={d.kind}
            disabled={!d.available || inject.isPending}
            className="items-start gap-3 py-2"
            onSelect={() =>
              inject.mutate(d.kind, { onSuccess: (r) => toast(r.label, { description: r.text }), onError: fail("That didn't happen") })
            }
          >
            <LightningIcon className="mt-0.5 size-4 shrink-0 text-warn" />
            <span className="min-w-0 flex-1">
              <span className="block text-sm text-foreground">{d.label}</span>
              <span className="mt-0.5 block text-xs text-fg-3">{d.available ? d.detail : `Not right now: ${d.why}.`}</span>
            </span>
          </DropdownMenuItem>
        ))}
        {!menu && <div className="px-2 py-2 text-xs text-fg-3">Checking what could go wrong…</div>}
        <DropdownMenuSeparator />
        <div className="px-2 py-1.5 text-xs text-fg-3">Story moments jump the clock to their time. Curveballs land at the current time.</div>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
