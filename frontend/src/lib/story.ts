/** Story mode state: where the story is, what it says, and the controls. The runner lives in
 *  features/story/StoryHost (it needs the router); this store is what the screens read. */
import { create } from "zustand"

interface StoryState {
  playing: boolean // a story run is on screen
  paused: boolean
  step: number
  caption: string
  target: string | undefined
  busy: boolean // setting up the next moment (switching seats, waiting for the shop)
  muted: boolean
  error: string | null
  seatCard: { name: string; title: string; description: string } | null // shown while switching seats
  set: (patch: Partial<Omit<StoryState, "set">>) => void
}

export const useStory = create<StoryState>((set) => ({
  playing: false,
  paused: false,
  step: 0,
  caption: "",
  target: undefined,
  busy: false,
  muted: false,
  error: null,
  seatCard: null,
  set: (patch) => set(patch),
}))

/** Asked for from outside the router (landing page, start page, Help): the host picks it up. */
export const storyRequests = new EventTarget()
export function requestStory() {
  storyRequests.dispatchEvent(new Event("start"))
}
