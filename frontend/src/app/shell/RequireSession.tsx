import { Navigate, useLocation } from "react-router"

import { isSessionLive, useSession } from "@/lib/session"

/** Gate for every in-app route: no sandbox session, back to the persona picker. */
export function RequireSession({ children }: { children: React.ReactNode }) {
  const session = useSession()
  const location = useLocation()
  if (!isSessionLive(session)) {
    return <Navigate to="/start" replace state={{ from: location.pathname }} />
  }
  return <>{children}</>
}
