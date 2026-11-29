import { ArrowsLeftRightIcon, CheckIcon, PlugsConnectedIcon, SignOutIcon } from "@phosphor-icons/react"
import { useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { useNavigate } from "react-router"
import { toast } from "sonner"

import { homeFor } from "@/app/nav"
import { ConnectAgent } from "@/app/shell/ConnectAgent"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { api } from "@/lib/api/client"
import type { Persona, SessionOut } from "@/lib/api/types"
import { disconnectLive } from "@/lib/live"
import { usePersonas } from "@/lib/queries"
import { useSession } from "@/lib/session"
import { useUi } from "@/lib/ui"
import { initials } from "@/lib/utils"

export function PersonaAvatar({ persona, size = "md" }: { persona: Pick<Persona, "name">; size?: "sm" | "md" }) {
  return (
    <span
      className={
        size === "sm"
          ? "grid size-6 place-items-center rounded-full bg-surface-3 text-2xs font-semibold text-fg-2"
          : "grid size-8 place-items-center rounded-full bg-surface-3 text-xs font-semibold text-fg-2"
      }
    >
      {initials(persona.name)}
    </span>
  )
}

export function PersonaMenu() {
  const persona = useSession((s) => s.persona)
  const setSession = useSession((s) => s.set)
  const clear = useSession((s) => s.clear)
  const { data: personas } = usePersonas()
  const navigate = useNavigate()
  const qc = useQueryClient()
  const [connect, setConnect] = useState(false)

  if (!persona) return null

  async function switchTo(p: Persona) {
    try {
      const out = await api.post<SessionOut>("/api/sessions/persona", { persona_id: p.id })
      navigate(homeFor(out.persona.role)) // leave the old screen first: its queries mustn't refetch as the new seat
      setSession(out)
      useUi.setState({ viewStoreId: null })
      window.setTimeout(() => void qc.invalidateQueries(), 0)
      toast.success(`You're now ${out.persona.name}`, { description: `${out.persona.title} · same simulated day` })
    } catch (e) {
      toast.error("Couldn't switch seats", { description: e instanceof Error ? e.message : undefined })
    }
  }

  function endSession() {
    disconnectLive()
    clear()
    qc.clear()
    navigate("/start")
  }

  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger
          aria-label={`Signed in as ${persona.name}. Switch seat`}
          className="mt-1 rounded-full outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <PersonaAvatar persona={persona} />
        </DropdownMenuTrigger>
        <DropdownMenuContent side="right" align="end" sideOffset={10} className="w-72">
          <DropdownMenuLabel className="flex items-center gap-2.5 py-2">
            <PersonaAvatar persona={persona} />
            <div className="min-w-0">
              <div className="truncate text-sm font-medium text-foreground">{persona.name}</div>
              <div className="truncate text-xs font-normal text-fg-3">{persona.title}</div>
            </div>
          </DropdownMenuLabel>
          <DropdownMenuSeparator />
          <DropdownMenuGroup>
            <DropdownMenuLabel className="flex items-center gap-1.5 text-2xs font-medium tracking-wide text-fg-3 uppercase">
              <ArrowsLeftRightIcon className="size-3" /> Switch seat (same day)
            </DropdownMenuLabel>
            {personas?.map((p) => (
              <DropdownMenuItem key={p.id} onSelect={() => p.id !== persona.id && switchTo(p)}>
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
          {persona.role !== "customer" && (
            <DropdownMenuItem onSelect={() => setConnect(true)}>
              <PlugsConnectedIcon /> Connect another agent (MCP)
            </DropdownMenuItem>
          )}
          <DropdownMenuItem onSelect={endSession}>
            <SignOutIcon /> End session and start over
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
      <ConnectAgent open={connect} onOpenChange={setConnect} />
    </>
  )
}
