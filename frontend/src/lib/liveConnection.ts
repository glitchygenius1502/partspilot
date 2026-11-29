/** One live session socket per page tree: deltas patch the caches, a resync refetches everything. */
import { useQueryClient } from "@tanstack/react-query"
import { useEffect } from "react"

import { applyGovernanceDelta } from "@/lib/governance"
import { connectLive, disconnectLive, onDelta, onResync } from "@/lib/live"
import { useSession } from "@/lib/session"
import { applyDelta } from "@/lib/shop"
import { applyTransferDelta } from "@/lib/sourcing"

export function useLiveConnection(extra?: () => void) {
  const token = useSession((s) => s.token)
  const qc = useQueryClient()
  useEffect(() => {
    if (!token) return
    connectLive(token)
    return () => disconnectLive() // leaving (or a cleared session) closes the socket too
  }, [token])
  useEffect(() => onResync(() => qc.invalidateQueries()), [qc])
  useEffect(
    () =>
      onDelta((delta) => {
        const sid = useSession.getState().sessionId
        applyDelta(qc, sid, delta)
        applyTransferDelta(qc, sid, delta)
        applyGovernanceDelta(qc, sid, delta)
        extra?.()
      }),
    [qc, extra]
  )
}
