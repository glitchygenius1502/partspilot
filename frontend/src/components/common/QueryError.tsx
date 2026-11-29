import { ArrowClockwiseIcon, CloudSlashIcon } from "@phosphor-icons/react"

import { EmptyState } from "@/components/common/EmptyState"
import { Button } from "@/components/ui/button"
import { ApiError } from "@/lib/api/client"

/** A request failed: say what didn't load, why if we know, and offer to try again. */
export function QueryError({ what, error, onRetry, className }: { what: string; error?: unknown; onRetry?: () => void; className?: string }) {
  const detail = error instanceof ApiError ? error.detail : null
  return (
    <EmptyState
      icon={<CloudSlashIcon />}
      title={`Couldn't load ${what}`}
      className={className}
      action={
        onRetry ? (
          <Button size="sm" variant="outline" onClick={onRetry}>
            <ArrowClockwiseIcon /> Try again
          </Button>
        ) : undefined
      }
    >
      {detail ?? "The server didn't answer. It may be restarting; try again in a moment."}
    </EmptyState>
  )
}
