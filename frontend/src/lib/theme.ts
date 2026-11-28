import { create } from "zustand"
import { persist } from "zustand/middleware"

export type ThemePref = "light" | "dark" | "system"
export type ResolvedTheme = "light" | "dark"

const media = () => window.matchMedia("(prefers-color-scheme: dark)")

export function resolveTheme(pref: ThemePref): ResolvedTheme {
  if (pref === "system") return media().matches ? "dark" : "light"
  return pref
}

function applyTheme(pref: ThemePref) {
  const resolved = resolveTheme(pref)
  const root = document.documentElement
  root.classList.toggle("dark", resolved === "dark")
  root.style.colorScheme = resolved
}

interface ThemeState {
  pref: ThemePref
  resolved: ResolvedTheme
  setPref: (pref: ThemePref) => void
  toggle: () => void
}

export const useTheme = create<ThemeState>()(
  persist(
    (set, get) => ({
      pref: "dark",
      resolved: "dark",
      setPref: (pref) => {
        applyTheme(pref)
        set({ pref, resolved: resolveTheme(pref) })
      },
      toggle: () => get().setPref(get().resolved === "dark" ? "light" : "dark"),
    }),
    {
      name: "pp-theme",
      partialize: (s) => ({ pref: s.pref }),
      onRehydrateStorage: () => (state) => {
        if (state) state.setPref(state.pref)
      },
    }
  )
)

/** Keep "system" in sync with the OS setting. Call once at startup. */
export function watchSystemTheme() {
  const mq = media()
  const onChange = () => {
    const { pref, setPref } = useTheme.getState()
    if (pref === "system") setPref("system")
  }
  mq.addEventListener("change", onChange)
  applyTheme(useTheme.getState().pref)
  return () => mq.removeEventListener("change", onChange)
}
