import { FlaskIcon, MoonIcon, SunIcon } from "@phosphor-icons/react"
import { NavLink, useLocation } from "react-router"

import { NAV, NAV_GROUPS } from "@/app/nav"
import { PersonaMenu } from "@/app/shell/PersonaMenu"
import { LogoMark } from "@/components/brand/Logo"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { useActions, useOwnStore } from "@/lib/governance"
import { useSession } from "@/lib/session"
import { useTransfers } from "@/lib/sourcing"
import { useTheme } from "@/lib/theme"
import { cn } from "@/lib/utils"

function RailLink({
  to,
  label,
  hint,
  icon: Icon,
  badge,
  keys,
  group,
}: {
  to: string
  label: string
  hint?: string
  icon: typeof FlaskIcon
  badge?: number
  keys?: string
  group?: string
}) {
  const { pathname } = useLocation()
  const active = pathname === to || pathname.startsWith(`${to}/`)
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <NavLink
          to={to}
          aria-label={label}
          // A plain class string: the tooltip trigger merges class names, and would turn a class
          // function into text (every link then picked up the active styles).
          className={cn(
            "group relative grid size-10 place-items-center rounded-lg text-fg-3 transition-[background-color,color,box-shadow] duration-200 hover:bg-surface-2 hover:text-foreground",
            active &&
              "bg-brand-soft text-brand-ink shadow-[inset_0_0_0_1px_color-mix(in_oklab,var(--brand)_35%,transparent),0_0_22px_-8px_var(--brand)] hover:bg-brand-soft hover:text-brand-ink"
          )}
        >
          <span
            className={cn(
              "absolute top-2 bottom-2 -left-2 w-0.5 rounded-full bg-brand shadow-[0_0_10px_var(--brand)] transition-opacity",
              active ? "opacity-100" : "opacity-0"
            )}
          />
          <Icon className="size-5" weight={active ? "fill" : "regular"} />
          {badge ? (
            <span className="absolute top-1 right-1 grid min-w-4 place-items-center rounded-full bg-warn px-1 font-mono text-[0.625rem] leading-4 font-semibold text-background">
              {badge}
            </span>
          ) : null}
        </NavLink>
      </TooltipTrigger>
      <TooltipContent side="right" sideOffset={10}>
        <div className="flex items-center gap-3">
          <span className="font-medium">{label}</span>
          {group && <span className="text-2xs tracking-wide text-fg-3 uppercase">{group}</span>}
          {keys && <span className="ml-auto font-mono text-2xs text-fg-3">{keys}</span>}
        </div>
        {hint && <div className="text-fg-3">{hint}</div>}
      </TooltipContent>
    </Tooltip>
  )
}

export function NavRail() {
  const resolved = useTheme((s) => s.resolved)
  const myStore = useSession((s) => s.persona?.store_id ?? "downtown")
  const { data: book } = useTransfers(myStore)
  const waiting = book?.supplying.filter((x) => x.status === "pending_approval").length ?? 0
  const { staff } = useOwnStore()
  const { data: actions } = useActions(myStore, staff)
  const approvals = (actions ?? []).filter((a) => a.status === "pending_approval").length
  const hintFor = (to: string, hint: string) =>
    to.endsWith("parts-desk") && waiting
      ? `${waiting} transfer request(s) waiting on you`
      : to.endsWith("control-tower") && approvals
        ? `${approvals} action(s) waiting for approval`
        : hint
  const badgeFor = (to: string) => (to.endsWith("parts-desk") ? waiting : to.endsWith("control-tower") ? approvals : undefined)
  const toggle = useTheme((s) => s.toggle)

  return (
    <nav
      aria-label="Primary"
      className="flex w-14 shrink-0 flex-col items-center border-r border-border bg-surface py-3"
    >
      <NavLink to="/app/control-tower" aria-label="PartsPilot home" className="mb-4 rounded-md">
        <LogoMark className="size-7" />
      </NavLink>
      <div className="flex flex-col items-center">
        {NAV_GROUPS.map((group, i) => (
          <div key={group} role="group" aria-label={group} className="flex flex-col items-center gap-1">
            {i > 0 && <span className="my-1.5 h-px w-6 bg-border" aria-hidden="true" />}
            {NAV.filter((item) => item.group === group).map((item) => (
              <RailLink
                key={item.to}
                to={item.to}
                label={item.label}
                hint={hintFor(item.to, item.hint)}
                icon={item.icon}
                badge={badgeFor(item.to)}
                keys={item.keys}
                group={group}
              />
            ))}
          </div>
        ))}
      </div>
      <div className="mt-auto flex flex-col items-center gap-1">
        <RailLink to="/lab" label="Design lab" hint="Components in every state" icon={FlaskIcon} />
        <Tooltip>
          <TooltipTrigger asChild>
            <button
              type="button"
              onClick={toggle}
              aria-label={resolved === "dark" ? "Switch to light theme" : "Switch to dark theme"}
              className="grid size-10 place-items-center rounded-md text-fg-3 transition-colors hover:bg-surface-2 hover:text-foreground"
            >
              {resolved === "dark" ? <SunIcon className="size-5" /> : <MoonIcon className="size-5" />}
            </button>
          </TooltipTrigger>
          <TooltipContent side="right" sideOffset={10}>
            {resolved === "dark" ? "Light theme" : "Dark theme"}
          </TooltipContent>
        </Tooltip>
        <PersonaMenu />
      </div>
    </nav>
  )
}
