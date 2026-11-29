import { WifiSlashIcon } from "@phosphor-icons/react"
import { useEffect, useState } from "react"

import { useLive } from "@/lib/live"

/** A slim notice while the live connection is being re-established (after a short grace period,
 *  so a quick blip doesn't flash). Nothing is lost: missed changes are fetched on reconnect. */
export function ReconnectBanner() {
  const status = useLive((s) => s.status)
  const [show, setShow] = useState(false)
  useEffect(() => {
    if (status !== "reconnecting") {
      const id = window.setTimeout(() => setShow(false), 0)
      return () => window.clearTimeout(id)
    }
    const id = window.setTimeout(() => setShow(true), 1500)
    return () => window.clearTimeout(id)
  }, [status])
  if (!show) return null
  return (
    <div role="status" className="flex items-center justify-center gap-2 border-b border-warn/30 bg-warn-soft px-4 py-1.5 text-xs text-foreground">
      <WifiSlashIcon className="size-3.5 text-warn" />
      Reconnecting to the shop… anything that changes meanwhile shows up as soon as we're back.
    </div>
  )
}
