import { ArrowClockwiseIcon, HouseIcon, WarningOctagonIcon } from "@phosphor-icons/react"
import { isRouteErrorResponse, Link, useRouteError } from "react-router"

import { Button } from "@/components/ui/button"

/** Something broke while showing a screen: say so plainly and offer a way back. */
export function RouteError() {
  const error = useRouteError()
  const notFound = isRouteErrorResponse(error) && error.status === 404
  const detail = isRouteErrorResponse(error) ? `${error.status} ${error.statusText}` : error instanceof Error ? error.message : ""
  // A new deploy can leave an open tab asking for a code chunk that no longer exists: reload fixes it.
  const stale = /dynamically imported module|Importing a module script failed|Failed to fetch/i.test(detail)
  return (
    <div className="grid min-h-dvh place-items-center bg-background px-6">
      <div className="max-w-md text-center">
        <WarningOctagonIcon className="mx-auto size-10 text-fg-3" />
        <h1 className="mt-4 text-xl font-semibold text-foreground">
          {notFound ? "That page doesn't exist" : stale ? "PartsPilot was updated" : "Something went wrong on this screen"}
        </h1>
        <p className="mt-2 text-sm text-fg-2">
          {notFound
            ? "The link may be old. Your demo session is still here."
            : stale
              ? "Reload to get the latest version. Your demo session is kept."
              : "Your demo session and everything in it are safe. Reload the screen, or go back to the start."}
        </p>
        {detail && !notFound && <p className="mt-3 font-mono text-2xs break-words text-fg-4">{detail}</p>}
        <div className="mt-6 flex justify-center gap-2">
          <Button onClick={() => window.location.reload()}>
            <ArrowClockwiseIcon /> Reload
          </Button>
          <Button asChild variant="outline">
            <Link to="/start">
              <HouseIcon /> Back to the start
            </Link>
          </Button>
        </div>
      </div>
    </div>
  )
}
