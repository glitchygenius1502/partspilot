/** Help: the shortcuts sheet, and the guided tour / story mode starters once they're registered. */
import { create } from "zustand"

interface HelpState {
  shortcutsOpen: boolean
  setShortcutsOpen: (open: boolean) => void
  startTour: (() => void) | null
  startStory: (() => void) | null
  register: (kind: "tour" | "story", start: (() => void) | null) => void
}

export const useHelp = create<HelpState>((set) => ({
  shortcutsOpen: false,
  setShortcutsOpen: (shortcutsOpen) => set({ shortcutsOpen }),
  startTour: null,
  startStory: null,
  register: (kind, start) => set(kind === "tour" ? { startTour: start } : { startStory: start }),
}))
