import { useEffect } from "react"
import { useNavigate } from "react-router"

import { NAV } from "@/app/nav"
import { useHelp } from "@/lib/help"
import { isTypingTarget } from "@/lib/utils"

/** "G then T" style navigation and "?" for the list, anywhere in the office app. */
export function useGlobalShortcuts() {
  const navigate = useNavigate()
  const setOpen = useHelp((s) => s.setShortcutsOpen)
  useEffect(() => {
    let pendingG = 0
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey || isTypingTarget(e)) return
      if (e.key === "?") {
        e.preventDefault()
        setOpen(true)
        return
      }
      const key = e.key.toLowerCase()
      if (key === "g") {
        pendingG = performance.now()
        return
      }
      if (pendingG && performance.now() - pendingG < 1200) {
        const item = NAV.find((n) => n.keys.split(" ")[1]?.toLowerCase() === key)
        pendingG = 0
        if (item) {
          e.preventDefault()
          navigate(item.to)
        }
      }
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [navigate, setOpen])
}
