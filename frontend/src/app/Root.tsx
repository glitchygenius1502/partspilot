import { lazy, Suspense, useEffect, useState } from "react"
import { Outlet } from "react-router"

import { useStory } from "@/lib/story"

// In their own chunks, fetched once the page has painted (or right away when someone asks for the
// story), so the landing page never waits on them.
const TourHost = lazy(() => import("@/features/tour/Tour").then((m) => ({ default: m.TourHost })))
const StoryHost = lazy(() => import("@/features/story/StoryHost").then((m) => ({ default: m.StoryHost })))

function useAfterFirstPaint(): boolean {
  const [ready, setReady] = useState(() => useStory.getState().pending)
  useEffect(() => {
    if (ready) return
    const go = () => setReady(true)
    const hasIdle = typeof window.requestIdleCallback === "function" // not in every browser
    const id = hasIdle ? window.requestIdleCallback(go, { timeout: 2500 }) : window.setTimeout(go, 1500)
    const unsubscribe = useStory.subscribe((s) => s.pending && go())
    return () => {
      unsubscribe()
      if (hasIdle) window.cancelIdleCallback(id)
      else window.clearTimeout(id)
    }
  }, [ready])
  return ready
}

/** Above every screen: the guided tour and story mode follow the user across seats. */
export function Root() {
  const ready = useAfterFirstPaint()
  return (
    <>
      <Outlet />
      {ready && (
        <Suspense fallback={null}>
          <TourHost />
          <StoryHost />
        </Suspense>
      )}
    </>
  )
}
