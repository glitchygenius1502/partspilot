import { Outlet } from "react-router"

import { AgentsPanel } from "@/app/shell/AgentsPanel"
import { CommandMenu } from "@/app/shell/CommandMenu"
import { ShortcutsDialog } from "@/app/shell/Shortcuts"
import { AgentDock } from "@/features/agent/AgentDock"
import { useAgent } from "@/lib/agent"
import { ReconnectBanner } from "@/components/common/ReconnectBanner"
import { cn } from "@/lib/utils"
import { NavRail } from "@/app/shell/NavRail"
import { TopBar } from "@/app/shell/TopBar"
import { useLiveConnection } from "@/lib/liveConnection"
import { useGlobalShortcuts } from "@/lib/shortcuts"
import { ReducedMotion } from "@/components/common/ReducedMotion"
export { RequireSession } from "@/app/shell/RequireSession"

function AppShellScreen() {
  useLiveConnection()
  useGlobalShortcuts()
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
        <ReconnectBanner />
        <main id="main" className="min-h-0 flex-1 overflow-auto">
          <Outlet />
        </main>
      </div>
      <CommandMenu />
      <ShortcutsDialog />
      <AgentsPanel />
      <AgentDock />
    </div>
  )
}

export function AppShell() {
  return (
    <ReducedMotion>
      <AppShellScreen />
    </ReducedMotion>
  )
}
