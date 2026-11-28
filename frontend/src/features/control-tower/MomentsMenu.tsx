import { CheckIcon, FilmSlateIcon, PlayIcon } from "@phosphor-icons/react"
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
import { fmtClock } from "@/lib/time"

/** The scripted beats of the demo day. The full simulator (play, speed, any disruption) replaces this later. */
export function MomentsMenu() {
  const { data: steps } = useScript()
  const run = useRunScriptStep()

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="outline" size="sm" className="gap-1.5">
          <FilmSlateIcon /> Demo moments
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-[22rem]">
        <DropdownMenuLabel className="text-2xs font-medium tracking-wide text-fg-3 uppercase">
          Play the next moment of the day
        </DropdownMenuLabel>
        {steps?.map((s) => (
          <DropdownMenuItem
            key={s.id}
            disabled={s.done || run.isPending}
            className="items-start gap-3 py-2"
            onSelect={() =>
              run.mutate(s.id, {
                onSuccess: () => toast(s.label, { description: s.detail }),
                onError: (e) => toast.error("Couldn't play that moment", { description: e instanceof ApiError ? e.detail : undefined }),
              })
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
        <div className="px-2 py-1.5 text-xs text-fg-3">Each moment jumps the shop clock to its time.</div>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
