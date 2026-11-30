import { lazy, Suspense, useEffect, useState } from "react"
import { Outlet } from "react-router"

import { useStory } from "@/lib/story"

// In their own chunks, fetched after the first screen has painted (or right away when someone asks
// for the story), so the landing page never waits on them.
const TourHost = lazy(() => import("@/features/tour/Tour").then((m) => ({ default: m.TourHost })))
const StoryHost = lazy(() => import("@/features/story/StoryHost").then((m) => ({ default: m.StoryHost })))

function useAfterFirstPaint(): boolean {
  const [ready, setReady] = useState(() => useStory.getState().pending)
  useEffect(() => {
    if (ready) return
    const go = () => setReady(true)
    // A couple of seconds after the page has loaded: by then the first screen has painted.
    let timer = 0
    const later = () => (timer = window.setTimeout(go, 2000))
    if (document.readyState === "complete") later()
    else window.addEventListener("load", later, { once: true })
    const unsubscribe = useStory.subscribe((s) => s.pending && go())
    if (useStory.getState().pending) go() // asked for before this effect ran
    return () => {
      unsubscribe()
      window.removeEventListener("load", later)
      window.clearTimeout(timer)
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
