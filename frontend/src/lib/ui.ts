import { create } from "zustand"

import { useSession } from "@/lib/session"

interface UiState {
  /** Store currently being viewed (defaults to the persona's own store). */
  viewStoreId: string | null
  commandOpen: boolean
  setViewStore: (id: string) => void
  setCommandOpen: (open: boolean) => void
}

export const useUi = create<UiState>((set) => ({
  viewStoreId: null,
  commandOpen: false,
  setViewStore: (id) => set({ viewStoreId: id }),
  setCommandOpen: (open) => set({ commandOpen: open }),
}))

/** The store being viewed: explicit choice, else the persona's own store. */
export function useViewStoreId(): string {
  const view = useUi((s) => s.viewStoreId)
  const own = useSession((s) => s.persona?.store_id)
  return view ?? own ?? "downtown"
}
