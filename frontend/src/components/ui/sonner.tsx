import { Toaster as Sonner, type ToasterProps } from "sonner"
import { CheckCircleIcon, InfoIcon, WarningIcon, XCircleIcon, SpinnerIcon } from "@phosphor-icons/react"
import { useSyncExternalStore } from "react"

import { useStory } from "@/lib/story"
import { useTheme } from "@/lib/theme"

const NARROW = "(max-width: 640px)"
const subscribe = (cb: () => void) => {
  const mq = window.matchMedia(NARROW)
  mq.addEventListener("change", cb)
  return () => mq.removeEventListener("change", cb)
}

const Toaster = ({ ...props }: ToasterProps) => {
  const theme = useTheme((s) => s.resolved)
  // On a phone the bottom is where you type and hold the mic, so toasts drop in from the top.
  const narrow = useSyncExternalStore(subscribe, () => window.matchMedia(NARROW).matches, () => false)
  const story = useStory((s) => s.playing) // the story's captions own the bottom of the screen

  return (
    <Sonner
      theme={theme}
      className="toaster group"
      position={narrow || story ? "top-center" : "bottom-center"}
      icons={{
        success: <CheckCircleIcon weight="fill" className="size-4 text-ok" />,
        info: <InfoIcon weight="fill" className="size-4 text-info" />,
        warning: <WarningIcon weight="fill" className="size-4 text-warn" />,
        error: <XCircleIcon weight="fill" className="size-4 text-danger" />,
        loading: <SpinnerIcon className="size-4 animate-spin text-fg-3" />,
      }}
      style={
        {
          "--normal-bg": "var(--surface-raised)",
          "--normal-text": "var(--foreground)",
          "--normal-border": "var(--border-strong)",
          "--border-radius": "var(--radius-lg)",
        } as React.CSSProperties
      }
      toastOptions={{
        classNames: {
          toast: "cn-toast !shadow-float !text-sm",
          description: "!text-fg-3",
        },
      }}
      {...props}
    />
  )
}

export { Toaster }
