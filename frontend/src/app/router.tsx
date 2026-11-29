import { createBrowserRouter, Navigate, Outlet } from "react-router"

import { RequireSession } from "@/app/shell/RequireSession"

// Every screen loads on demand: the landing page and the persona picker don't pay for the app.

export const router = createBrowserRouter([
  { path: "/", lazy: () => import("@/features/landing/LandingPage").then((m) => ({ Component: m.LandingPage })) },
  { path: "/start", lazy: () => import("@/features/start/StartPage").then((m) => ({ Component: m.StartPage })) },
  { path: "/lab", lazy: () => import("@/features/lab/LabPage").then((m) => ({ Component: m.LabPage })) },
  {
    path: "/app",
    lazy: () =>
      import("@/app/shell/AppShell").then((m) => ({
        Component: () => (
          <RequireSession>
            <m.AppShell />
          </RequireSession>
        ),
      })),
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
        lazy: () => import("@/features/network/NetworkPage").then((m) => ({ Component: m.NetworkPage })),
      },
      {
        path: "impact",
        lazy: () => import("@/features/impact/ImpactPage").then((m) => ({ Component: m.ImpactPage })),
      },
      {
        path: "insights",
        lazy: () => import("@/features/insights/InsightsPage").then((m) => ({ Component: m.InsightsPage })),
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
    element: <RequireSession><Outlet /></RequireSession>,
    children: [{ index: true, lazy: () => import("@/features/tech/TechPage").then((m) => ({ Component: m.TechPage })) }],
  },
  {
    path: "/status/:roId?",
    element: <RequireSession><Outlet /></RequireSession>,
    children: [{ index: true, lazy: () => import("@/features/status/StatusPage").then((m) => ({ Component: m.StatusPage })) }],
  },
  { path: "*", element: <Navigate to="/start" replace /> },
])
