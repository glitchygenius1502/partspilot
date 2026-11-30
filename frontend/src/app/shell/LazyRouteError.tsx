import { lazy, Suspense } from "react"

/** If the error screen's own chunk can't load (a new deploy, or offline), this still says what to do. */
function Reload() {
  return (
    <div role="alert" className="grid min-h-dvh place-items-center p-6 text-center">
      <div>
        <p className="text-base font-medium text-foreground">PartsPilot was updated</p>
        <p className="mt-1 text-sm text-fg-3">Reload to get the latest version.</p>
        <button type="button" onClick={() => window.location.reload()} className="mt-4 rounded-md border border-border-strong px-3 py-1.5 text-sm text-foreground">
          Reload
        </button>
      </div>
    </div>
  )
}

// The full error screen loads only when something actually breaks, so it never weighs on a normal visit.
const Screen = lazy(() =>
  import("@/app/shell/RouteError").then(
    (m) => ({ default: m.RouteError }),
    () => ({ default: Reload })
  )
)

export function RouteError() {
  return (
    <Suspense fallback={<div className="grid min-h-dvh place-items-center text-sm text-fg-3">Something went wrong…</div>}>
      <Screen />
    </Suspense>
  )
}
