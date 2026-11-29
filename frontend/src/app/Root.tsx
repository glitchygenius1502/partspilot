import { Outlet } from "react-router"

import { StoryHost } from "@/features/story/StoryHost"
import { TourHost } from "@/features/tour/Tour"

/** Above every screen: the guided tour and story mode follow the user across seats. */
export function Root() {
  return (
    <>
      <Outlet />
      <TourHost />
      <StoryHost />
    </>
  )
}

// Every screen loads on demand: the landing page and the persona picker don't pay for the app.
