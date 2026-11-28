import type { ReactNode } from "react"

import { cn } from "@/lib/utils"

export function PageHeader({
  title,
  meta,
  actions,
  className,
}: {
  title: string
  meta?: ReactNode
  actions?: ReactNode
  className?: string
}) {
  return (
    <div className={cn("flex h-14 shrink-0 items-center gap-4 border-b border-border bg-surface px-5", className)}>
      <div className="min-w-0">
        <h1 className="truncate text-[0.9375rem] font-semibold tracking-[-0.01em] text-foreground">{title}</h1>
      </div>
      {meta && <div className="truncate text-sm text-fg-3">{meta}</div>}
      {actions && <div className="ml-auto flex items-center gap-2">{actions}</div>}
    </div>
  )
}
