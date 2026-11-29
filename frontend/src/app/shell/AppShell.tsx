import { useQueryClient } from "@tanstack/react-query"
import { useEffect } from "react"
import { Navigate, Outlet, useLocation } from "react-router"

import { CommandMenu } from "@/app/shell/CommandMenu"
import { AgentDock } from "@/features/agent/AgentDock"
import { useAgent } from "@/lib/agent"
import { cn } from "@/lib/utils"
import { NavRail } from "@/app/shell/NavRail"
import { TopBar } from "@/app/shell/TopBar"
import { connectLive, disconnectLive, onDelta, onResync } from "@/lib/live"
import { isSessionLive, useSession } from "@/lib/session"
import { applyGovernanceDelta } from "@/lib/governance"
import { applyDelta } from "@/lib/shop"
import { applyTransferDelta } from "@/lib/sourcing"

/** Gate for every in-app route: no sandbox session, back to the persona picker. */
export function RequireSession({ children }: { children: React.ReactNode }) {
  const session = useSession()
  const location = useLocation()
  if (!isSessionLive(session)) {
    return <Navigate to="/start" replace state={{ from: location.pathname }} />
  }
  return <>{children}</>
}

function useLiveConnection() {
  const token = useSession((s) => s.token)
  const qc = useQueryClient()
  useEffect(() => {
    if (!token) return
    connectLive(token)
    return () => disconnectLive() // leaving the app (or a cleared session) closes the socket too
  }, [token])
  useEffect(() => onResync(() => qc.invalidateQueries()), [qc])
  useEffect(
    () =>
      onDelta((delta) => {
        const sid = useSession.getState().sessionId
        applyDelta(qc, sid, delta)
        applyTransferDelta(qc, sid, delta)
        applyGovernanceDelta(qc, sid, delta)
      }),
    [qc]
  )
}

export function AppShell() {
  useLiveConnection()
  const agentOpen = useAgent((s) => s.open)
  return (
    <div className="flex h-dvh overflow-hidden bg-background">
      <a
        href="#main"
        className="sr-only z-50 rounded-md bg-surface px-3 py-2 focus:not-sr-only focus:absolute focus:top-2 focus:left-2"
      >
        Skip to content
      </a>
      <NavRail />
      <div className={cn("flex min-w-0 flex-1 flex-col transition-[padding] duration-200", agentOpen && "xl:pr-[440px]")}>
        <TopBar />
        <main id="main" className="min-h-0 flex-1 overflow-auto">
          <Outlet />
        </main>
      </div>
      <CommandMenu />
      <AgentDock />
    </div>
  )
}
