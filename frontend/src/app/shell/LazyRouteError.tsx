import { lazy, Suspense } from "react"

// The full error screen loads only when something actually breaks, so it never weighs on a normal visit.
const Screen = lazy(() => import("@/app/shell/RouteError").then((m) => ({ default: m.RouteError })))

export function RouteError() {
  return (
    <Suspense fallback={<div className="grid min-h-dvh place-items-center text-sm text-fg-3">Something went wrong…</div>}>
      <Screen />
    </Suspense>
  )
}
