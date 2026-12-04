import { ArrowsLeftRightIcon, CheckIcon, LifebuoyIcon, SignOutIcon } from "@phosphor-icons/react"

import { PersonaAvatar } from "@/app/shell/PersonaMenu"
import { useSeats } from "@/app/shell/seats"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { useHelp } from "@/lib/help"
import { useT, type Lang } from "@/lib/i18n"
import { usePersonas } from "@/lib/queries"
import { useSession } from "@/lib/session"

/** The phone seats' way out: another seat in the same day, this screen's tour, or start over. */
export function PhoneSeatMenu({ lang }: { lang?: Lang }) {
  const persona = useSession((s) => s.persona)
  const { data: personas } = usePersonas()
  const { switchTo, endSession } = useSeats()
  const startTour = useHelp((s) => s.startTour)
  const { t } = useT(lang)
  if (!persona) return null
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button size="icon-sm" variant="ghost" className="text-fg-3 hover:text-foreground" aria-label={t("tech.switch")} title={t("tech.switch")}>
          <ArrowsLeftRightIcon className="size-5" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" sideOffset={8} className="w-72">
        <DropdownMenuGroup>
          <DropdownMenuLabel className="text-2xs font-medium tracking-wide text-fg-3 uppercase">{t("seat.sameDay")}</DropdownMenuLabel>
          {personas?.map((p) => (
            <DropdownMenuItem key={p.id} onSelect={() => p.id !== persona.id && void switchTo(p)}>
              <PersonaAvatar persona={p} size="sm" />
              <span className="min-w-0 flex-1">
                <span className="block truncate">{p.name}</span>
                <span className="block truncate text-xs text-fg-3">{p.title}</span>
              </span>
              {p.id === persona.id && <CheckIcon className="text-brand-ink" />}
            </DropdownMenuItem>
          ))}
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        {startTour && (
          <DropdownMenuItem onSelect={() => startTour()}>
            <LifebuoyIcon /> {t("seat.tour")}
          </DropdownMenuItem>
        )}
        <DropdownMenuItem onSelect={endSession}>
          <SignOutIcon /> {t("seat.end")}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
