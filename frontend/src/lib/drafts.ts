import { create } from "zustand"

/** Edits to a customer text, kept per action so the inbox card and the RO panel show the same words. */
interface DraftState {
  bodies: Record<string, string>
  setBody: (actionId: string, body: string) => void
  clear: (actionId: string) => void
}

export const useDrafts = create<DraftState>((set) => ({
  bodies: {},
  setBody: (actionId, body) => set((s) => ({ bodies: { ...s.bodies, [actionId]: body } })),
  clear: (actionId) =>
    set((s) => {
      const { [actionId]: _gone, ...rest } = s.bodies
      return { bodies: rest }
    }),
}))

/** After a decision removes the focused card, move focus to the next thing to act on. */
export function refocusWithin(scope: Element | null | undefined, leaving?: Element | null) {
  if (!scope) return
  const pick = () => {
    const candidates = [...scope.querySelectorAll<HTMLElement>("[data-primary-action]:not([disabled])")]
    const next = candidates.find((el) => !leaving?.contains(el)) ?? scope.querySelector<HTMLElement>("[data-focus-fallback]")
    next?.focus()
  }
  window.setTimeout(pick, 60)
  window.setTimeout(() => {
    // The decided card animates out; if focus went down with it, try again once it's gone.
    if (!document.activeElement || document.activeElement === document.body || leaving?.contains(document.activeElement)) pick()
  }, 400)
}
