import { create } from "zustand"
import { persist } from "zustand/middleware"

export type Zoom = "fit" | "hour" | "half"

interface Prefs {
  zoom: Zoom
  setZoom: (zoom: Zoom) => void
}

/** Small UI preferences that should survive a reload. */
export const usePrefs = create<Prefs>()(
  persist((set) => ({ zoom: "hour", setZoom: (zoom) => set({ zoom }) }), { name: "pp-prefs" })
)
