import { Toaster as Sonner, type ToasterProps } from "sonner"
import { CheckCircleIcon, InfoIcon, WarningIcon, XCircleIcon, SpinnerIcon } from "@phosphor-icons/react"

import { useTheme } from "@/lib/theme"

const Toaster = ({ ...props }: ToasterProps) => {
  const theme = useTheme((s) => s.resolved)

  return (
    <Sonner
      theme={theme}
      className="toaster group"
      position="bottom-center"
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
