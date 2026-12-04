import { Navigate, useLocation } from "react-router"

import { homeFor } from "@/app/nav"
import type { Role } from "@/lib/api/types"
import { isSessionLive, useSession } from "@/lib/session"

/** Which seats each part of the app is for. */
const AREAS: { path: string; roles: Role[] }[] = [
  { path: "/app", roles: ["service_manager", "advisor", "parts_manager"] },
  { path: "/tech", roles: ["technician"] },
  { path: "/lot", roles: ["lot_associate"] },
  { path: "/status", roles: ["customer"] },
]

/** Gate for every in-app route: no sandbox session, back to the persona picker; the wrong seat,
 * back to its own home. */
export function RequireSession({ children }: { children: React.ReactNode }) {
  const session = useSession()
  const location = useLocation()
  if (!isSessionLive(session)) {
    return <Navigate to="/start" replace state={{ from: location.pathname }} />
  }
  // Each seat has its own screens: a technician's link to the office (or a customer's to the tech
  // app) lands on their own home instead of a screen whose every request would be refused.
  const role = session.persona?.role
  const area = AREAS.find((a) => location.pathname === a.path || location.pathname.startsWith(`${a.path}/`))
  if (role && area && !area.roles.includes(role)) {
    return <Navigate to={homeFor(role)} replace />
  }
  return <>{children}</>
}
