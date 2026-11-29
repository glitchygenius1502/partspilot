import { ListChecksIcon } from "@phosphor-icons/react"
import { useState } from "react"
import { toast } from "sonner"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { ApiError } from "@/lib/api/client"
import type { ShelfCheck } from "@/lib/api/types"
import { useCount } from "@/lib/governance"
import { fmtClock } from "@/lib/time"

/** PartsPilot can't see the shelf. A person counts the bin; a short count becomes a real shortage. */
export function CountTask({ check, canCount, showRo = false }: { check: ShelfCheck; canCount: boolean; showRo?: boolean }) {
  const count = useCount()
  const [found, setFound] = useState(String(check.expected))
  const done = check.status === "done"
  const short = done && (check.found ?? 0) < check.expected
  return (
    <div className="rounded-md border border-border px-3 py-2.5">
      <div className="flex items-start gap-2.5">
        <ListChecksIcon className="mt-0.5 size-4 shrink-0 text-fg-3" />
        <div className="min-w-0 flex-1">
          <div className="text-xs text-foreground">
            Count bin <span className="font-mono font-medium">{check.bin}</span> · {check.description}
            {showRo && check.ro_number && <span className="text-fg-3"> · for RO {check.ro_number}</span>}
          </div>
          <div className="mt-0.5 font-mono text-2xs text-fg-3">
            {check.part_no} · system says {check.expected} · asked {fmtClock(check.requested_at)}
          </div>
        </div>
        {done && (
          <Badge variant={short ? "danger" : "ok"} className="shrink-0">
            {short ? `Only ${check.found}` : `${check.found} confirmed`}
          </Badge>
        )}
      </div>
      {!done && canCount && (
        <form
          className="mt-2 flex items-center gap-2 pl-6.5"
          onSubmit={(e) => {
            e.preventDefault()
            const n = Number.parseInt(found, 10)
            if (Number.isNaN(n) || n < 0) return
            count.mutate(
              { check, found: n },
              {
                onSuccess: () =>
                  toast(n < check.expected ? "Short count recorded" : "Count confirmed", {
                    description: n < check.expected ? "PartsPilot is re-checking every job that needs this part." : undefined,
                  }),
                onError: (err) => toast.error("Couldn't record the count", { description: err instanceof ApiError ? err.detail : undefined }),
              }
            )
          }}
        >
          <label className="text-2xs text-fg-3" htmlFor={`count-${check.id}`}>
            On the shelf
          </label>
          <Input
            id={`count-${check.id}`}
            inputMode="numeric"
            value={found}
            onChange={(e) => setFound(e.target.value.replace(/\D/g, "").slice(0, 4))}
            className="h-7 w-16 font-mono text-xs"
          />
          <Button size="xs" type="submit" variant="outline" disabled={count.isPending || found === ""}>
            Record count
          </Button>
        </form>
      )}
      {done && check.done_by && (
        <div className="mt-1 pl-6.5 text-2xs text-fg-3">
          {check.done_by} · {check.done_at != null && fmtClock(check.done_at)}
        </div>
      )}
    </div>
  )
}
