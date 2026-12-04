import { create } from "zustand"

/**
 * The repair order a person is pointing at, anywhere on the screen (a radar alert, an inbox card,
 * a job on the board), so the others can light up the same RO: the screen reads as one picture.
 */
export const useLinked = create<{ ro: string | null; point: (ro: string | null) => void }>((set) => ({
  ro: null,
  point: (ro) => set({ ro }),
}))

/** Handlers that point at `ro` while the element is hovered or focused. */
export function linkProps(ro: string | null | undefined) {
  const point = useLinked.getState().point
  return ro
    ? {
        onMouseEnter: () => point(ro),
        onMouseLeave: () => point(null),
        onFocus: () => point(ro),
        onBlur: () => point(null),
      }
    : {}
}
