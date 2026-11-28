import {
  ChartLineUpIcon,
  DeviceMobileIcon,
  FingerprintIcon,
  MapTrifoldIcon,
  PackageIcon,
  ShieldCheckIcon,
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
        element: (
          <PlannedView
            title="Parts Desk"
            icon={PackageIcon}
            summary="Transfer requests from sister stores, verify-picks, tomorrow's pre-pull list and stocking suggestions."
          />
        ),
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
        element: (
          <PlannedView title="Policies" icon={ShieldCheckIcon} summary="Autonomy tiers and the guardrails that decide what runs on its own." />
        ),
      },
      {
        path: "audit",
        element: (
          <PlannedView title="Audit" icon={FingerprintIcon} summary="A tamper-evident log of every recommendation and action, with its reasoning." />
        ),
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
