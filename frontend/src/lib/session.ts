import { create } from "zustand"
import { persist } from "zustand/middleware"

import type { Persona, SessionOut } from "@/lib/api/types"

interface SessionState {
  token: string | null
  expiresAt: number | null
  sessionId: string | null
  persona: Persona | null
  scenario: string | null
  seed: number | null
  notice: string | null
  set: (out: SessionOut) => void
  clear: (notice?: string) => void
  dismissNotice: () => void
}

export const useSession = create<SessionState>()(
  persist(
    (set) => ({
      token: null,
      expiresAt: null,
      sessionId: null,
      persona: null,
      scenario: null,
      seed: null,
      notice: null,
      set: (out) =>
        set({
          token: out.token,
          expiresAt: out.expires_at,
          sessionId: out.session_id,
          persona: out.persona,
          scenario: out.scenario,
          seed: out.seed,
          notice: null,
        }),
      clear: (notice) =>
        set({ token: null, expiresAt: null, sessionId: null, persona: null, notice: notice ?? null }),
      dismissNotice: () => set({ notice: null }),
    }),
    {
      // sessionStorage: each browser tab is its own sandbox, and nothing outlives the tab.
      name: "pp-session",
      storage: {
        getItem: (k) => {
          const v = sessionStorage.getItem(k)
          return v ? JSON.parse(v) : null
        },
        setItem: (k, v) => sessionStorage.setItem(k, JSON.stringify(v)),
        removeItem: (k) => sessionStorage.removeItem(k),
      },
      partialize: (s) =>
        ({
          token: s.token,
          expiresAt: s.expiresAt,
          sessionId: s.sessionId,
          persona: s.persona,
          scenario: s.scenario,
          seed: s.seed,
        }) as SessionState,
    }
  )
)

export function isSessionLive(state = useSession.getState()): boolean {
  return Boolean(state.token && state.expiresAt && state.expiresAt * 1000 > Date.now())
}
