import type { ReactNode } from "react"

import { cn } from "@/lib/utils"

export function EmptyState({
  icon,
  title,
  children,
  action,
  className,
}: {
  icon?: ReactNode
  title: string
  children?: ReactNode
  action?: ReactNode
  className?: string
}) {
  return (
    <div className={cn("relative flex flex-col items-center justify-center overflow-hidden px-6 py-14 text-center", className)}>
      <span
        aria-hidden="true"
        className="pointer-events-none absolute top-6 left-1/2 size-48 -translate-x-1/2 rounded-full bg-[radial-gradient(closest-side,color-mix(in_oklab,var(--brand)_12%,transparent),transparent)]"
      />
      {icon && (
        <div className="relative mb-4 grid size-12 place-items-center rounded-2xl bg-surface text-brand-ink shadow-[0_0_0_1px_color-mix(in_oklab,var(--brand)_28%,transparent),0_10px_30px_-12px_var(--brand)] [&_svg]:size-6">
          {icon}
        </div>
      )}
      <h3 className="relative text-sm font-semibold text-foreground">{title}</h3>
      {children && <div className="relative mt-1.5 max-w-sm text-sm text-fg-3">{children}</div>}
      {action && <div className="relative mt-5">{action}</div>}
    </div>
  )
}
