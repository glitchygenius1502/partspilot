import type { ReactNode } from "react"
import { useLocation } from "react-router"

import { NAV } from "@/app/nav"
import { cn } from "@/lib/utils"

/**
 * A page's title bar: the page's own icon in a lit tile (the same one the nav rail uses), the
 * title, a line of context and the page's actions. Frosted, so the glow behind the page shows.
 */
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
  const { pathname } = useLocation()
  const Icon = NAV.find((n) => pathname === n.to || pathname.startsWith(`${n.to}/`))?.icon
  return (
    <div
      className={cn(
        "relative flex h-14 shrink-0 items-center gap-3 border-b border-[var(--glass-line)] bg-surface/80 px-5 backdrop-blur-xl",
        className
      )}
    >
      {Icon && (
        <span
          aria-hidden="true"
          className="grid size-8 shrink-0 place-items-center rounded-lg bg-brand-soft text-brand-ink shadow-[inset_0_0_0_1px_color-mix(in_oklab,var(--brand)_30%,transparent),0_0_18px_-8px_var(--brand)]"
        >
          <Icon weight="duotone" className="size-[18px]" />
        </span>
      )}
      <div className="min-w-0">
        <h1 className="truncate text-[1.0625rem] font-semibold tracking-[-0.02em] text-foreground">{title}</h1>
      </div>
      {meta && <div className="hidden truncate text-sm text-fg-3 sm:block">{meta}</div>}
      {actions && <div className="ml-auto flex items-center gap-2">{actions}</div>}
    </div>
  )
}
