import {
  ChartLineUpIcon,
  DeviceMobileIcon,
  MapTrifoldIcon,
  WrenchIcon,
} from "@phosphor-icons/react"
import { createBrowserRouter, Navigate } from "react-router"

import { AppShell, RequireSession } from "@/app/shell/AppShell"
import { PlannedView } from "@/features/placeholder/PlannedView"
import { StartPage } from "@/features/start/StartPage"

export const router = createBrowserRouter([
  { path: "/", element: <Navigate to="/start" replace /> },
  { path: "/start", element: <StartPage /> },
  { path: "/lab", lazy: () => import("@/features/lab/LabPage").then((m) => ({ Component: m.LabPage })) },
  {
    path: "/app",
    element: (
      <RequireSession>
        <AppShell />
      </RequireSession>
    ),
    children: [
      { index: true, element: <Navigate to="control-tower" replace /> },
      {
        path: "control-tower",
        lazy: () => import("@/features/control-tower/ControlTowerPage").then((m) => ({ Component: m.ControlTowerPage })),
      },
      {
        path: "parts-desk",
        lazy: () => import("@/features/parts-desk/PartsDeskPage").then((m) => ({ Component: m.PartsDeskPage })),
      },
      {
        path: "network",
        element: (
          <PlannedView title="Network" icon={MapTrifoldIcon} summary="Where every part is across the group, and live transfer routes." />
        ),
      },
      {
        path: "impact",
        element: (
          <PlannedView
            title="Impact"
            icon={ChartLineUpIcon}
            summary="Idle bay-hours and labor profit recovered, with and without PartsPilot, on the same simulated day."
          />
        ),
      },
      {
        path: "policies",
        lazy: () => import("@/features/policies/PoliciesPage").then((m) => ({ Component: m.PoliciesPage })),
      },
      {
        path: "audit",
        lazy: () => import("@/features/audit/AuditPage").then((m) => ({ Component: m.AuditPage })),
      },
    ],
  },
  {
    path: "/tech",
    element: (
      <RequireSession>
        <PlannedView title="Technician app" icon={WrenchIcon} summary="Your queue, hands-free issue reports and scan-to-confirm picks." />
      </RequireSession>
    ),
  },
  {
    path: "/status/:roId?",
    element: (
      <RequireSession>
        <PlannedView title="Repair status" icon={DeviceMobileIcon} summary="Live status for your vehicle, with choices if anything changes." />
      </RequireSession>
    ),
  },
  { path: "*", element: <Navigate to="/start" replace /> },
])
