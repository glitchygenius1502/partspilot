/** Tour state: which seats were offered the tour, which finished it, and the one running now. */
import { create } from "zustand"
import { persist } from "zustand/middleware"

interface TourState {
  offered: Record<string, true> // seat -> the first-visit invitation was shown
  done: Record<string, true>
  active: string | null // seat whose tour is running
  step: number
  setOffered: (seat: string) => void
  start: (seat: string) => void
  go: (step: number) => void
  stop: (completed: boolean) => void
}

export const useTour = create<TourState>()(
  persist(
    (set, get) => ({
      offered: {},
      done: {},
      active: null,
      step: 0,
      setOffered: (seat) => set({ offered: { ...get().offered, [seat]: true } }),
      start: (seat) => set({ active: seat, step: 0, offered: { ...get().offered, [seat]: true } }),
      go: (step) => set({ step }),
      stop: (completed) => {
        const seat = get().active
        set({ active: null, step: 0, ...(seat && completed ? { done: { ...get().done, [seat]: true } } : {}) })
      },
    }),
    { name: "pp-tour", partialize: (s) => ({ offered: s.offered, done: s.done }) }
  )
)

/** Story mode sets this while it plays, so tours and their invitations stay out of the way. */
export const useTourMuted = create<{ muted: boolean; set: (m: boolean) => void }>((set) => ({ muted: false, set: (muted) => set({ muted }) }))
