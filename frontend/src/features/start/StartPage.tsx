import {
  ArrowRightIcon,
  ClipboardTextIcon,
  CarIcon,
  PlayCircleIcon,
  DeviceMobileIcon,
  HeadsetIcon,
  PackageIcon,
  SpinnerIcon,
  WarningCircleIcon,
  WrenchIcon,
  type Icon,
} from "@phosphor-icons/react"
import { useMutation } from "@tanstack/react-query"
import { motion } from "motion/react"
import { useEffect } from "react"
import { useNavigate } from "react-router"

import { homeFor } from "@/app/nav"
import { AiMark } from "@/components/brand/AiMark"
import { Wordmark } from "@/components/brand/Logo"
import { Button } from "@/components/ui/button"
import { Kbd } from "@/components/ui/kbd"
import { Skeleton } from "@/components/ui/skeleton"
import { api } from "@/lib/api/client"
import type { Persona, Role, SessionOut } from "@/lib/api/types"
import { usePersonas } from "@/lib/queries"
import { useSession } from "@/lib/session"
import { requestStory } from "@/lib/story"
import { cn } from "@/lib/utils"
import { ReducedMotion } from "@/components/common/ReducedMotion"

const ROLE_ICON: Record<Role, Icon> = {
  service_manager: ClipboardTextIcon,
  parts_manager: PackageIcon,
  advisor: HeadsetIcon,
  technician: WrenchIcon,
  lot_associate: CarIcon,
  customer: DeviceMobileIcon,
}

const STORE_LABEL: Record<string, string> = {
  downtown: "Downtown",
  northgate: "Northgate",
  westside: "Westside",
}

const SCENARIO_FACTS = [
  { k: "Stores", v: "3" },
  { k: "Bays at Downtown", v: "12" },
  { k: "Technicians", v: "8" },
  { k: "Jobs today", v: "44" },
]

function PersonaRow({
  persona,
  index,
  pending,
  disabled,
  onPick,
}: {
  persona: Persona
  index: number
  pending: boolean
  disabled: boolean
  onPick: () => void
}) {
  const RoleIcon = ROLE_ICON[persona.role]
  return (
    <motion.li
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ delay: 0.05 + index * 0.04, duration: 0.25, ease: [0.2, 0.8, 0.2, 1] }}
    >
      <button
        type="button"
        onClick={onPick}
        disabled={disabled}
        className={cn(
          "group flex w-full items-center gap-4 rounded-lg border border-border bg-surface px-4 py-3.5 text-left transition-[border-color,background-color] duration-150",
          "hover:border-border-strong hover:bg-surface-2/60 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
          "disabled:cursor-default",
          pending && "border-brand/60 bg-brand-soft"
        )}
      >
        <span className="grid size-9 shrink-0 place-items-center rounded-md border border-border bg-background text-fg-2 group-hover:text-foreground">
          <RoleIcon className="size-[18px]" />
        </span>
        <span className="min-w-0 flex-1">
          <span className="flex flex-wrap items-baseline gap-x-2">
            <span className="font-medium text-foreground">{persona.name}</span>
            <span className="text-sm text-fg-3">
              {persona.title} · {STORE_LABEL[persona.store_id] ?? persona.store_id}
            </span>
          </span>
          <span className="mt-0.5 block text-sm text-fg-3 sm:truncate">{persona.description}</span>
        </span>
        {pending ? (
          <span className="flex items-center gap-2 text-sm text-brand-ink">
            <SpinnerIcon className="size-4 animate-spin" /> Preparing the day
          </span>
        ) : (
          <span className="flex items-center gap-3">
            <Kbd className="hidden opacity-70 group-hover:opacity-100 sm:inline-flex">{index + 1}</Kbd>
            <ArrowRightIcon className="size-4 text-fg-4 transition-transform group-hover:translate-x-0.5 group-hover:text-fg-2" />
          </span>
        )}
      </button>
    </motion.li>
  )
}

function StartPageScreen() {
  const navigate = useNavigate()
  const setSession = useSession((s) => s.set)
  const notice = useSession((s) => s.notice)
  const { data: personas, isLoading, isError, refetch } = usePersonas()

  const start = useMutation({
    mutationFn: (persona: Persona) => api.postAnon<SessionOut>("/api/sessions", { persona_id: persona.id }),
    onSuccess: (out) => {
      setSession(out)
      navigate(homeFor(out.persona.role))
    },
  })

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (start.isPending || !personas || e.metaKey || e.ctrlKey || e.altKey) return
      const n = Number(e.key)
      const persona = Number.isInteger(n) ? personas[n - 1] : undefined
      if (persona) start.mutate(persona)
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [personas, start])

  return (
    <div className="grid min-h-dvh grid-cols-[minmax(0,1fr)] bg-background lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
      {/* Story */}
      <section className="relative hidden overflow-hidden border-r border-border bg-surface lg:flex lg:flex-col">
        <div className="hairline-grid pointer-events-none absolute inset-0 [background-size:48px_48px] opacity-60 [mask-image:radial-gradient(ellipse_at_30%_20%,black,transparent_70%)]" />
        <div className="relative flex flex-1 flex-col px-12 py-10">
          <Wordmark className="text-lg" />
          <div className="mt-auto mb-auto max-w-md pt-16">
            <p className="mb-4 inline-flex items-center gap-2 text-sm text-fg-3">
              <AiMark className="size-3.5" /> Service Parts Shortage Resolver
            </p>
            <h1 className="text-[2.5rem] leading-[1.08] font-semibold tracking-[-0.025em] text-foreground">
              Keep every bay earning.
            </h1>
            <p className="mt-4 text-base leading-relaxed text-fg-2">
              PartsPilot spots the missing part before the car is on the lift, finds it across the dealer
              group, and re-plans the shop so no bay sits idle. You stay in control of every decision.
            </p>
          </div>
          <div className="corner-plus relative rounded-lg border border-border bg-background/70 p-5 backdrop-blur-sm">
            <div className="flex items-center justify-between">
              <div>
                <div className="text-2xs font-medium tracking-wide text-fg-3 uppercase">Today's scenario</div>
                <div className="mt-1 font-medium text-foreground">Summit Auto Group · Austin, TX</div>
              </div>
              <span className="rounded-sm border border-border px-1.5 py-0.5 font-mono text-2xs text-fg-3">
                seed 42
              </span>
            </div>
            <dl className="mt-4 grid grid-cols-4 gap-3">
              {SCENARIO_FACTS.map((f) => (
                <div key={f.k}>
                  <dt className="text-xs text-fg-3">{f.k}</dt>
                  <dd className="mt-0.5 font-mono text-lg font-medium tabular text-foreground">{f.v}</dd>
                </div>
              ))}
            </dl>
            <p className="mt-4 border-t border-border pt-3 text-xs text-fg-3">
              Synthetic data. Every session is a private sandbox that resets when you leave.
            </p>
          </div>
        </div>
      </section>

      {/* Seats */}
      <section className="flex flex-col px-6 py-10 sm:px-12 lg:px-16">
        <div className="lg:hidden">
          <Wordmark className="text-lg" />
        </div>
        <div className="mx-auto my-auto w-full max-w-xl pt-10 lg:pt-0">
          <h2 className="text-xl font-semibold tracking-[-0.01em] text-foreground">Choose a seat</h2>
          <p className="mt-1.5 text-sm text-fg-3">
            Everyone shares the same simulated day. You can switch seats at any time.
          </p>
          <button
            type="button"
            onClick={requestStory}
            className="ring-ai mt-4 flex w-full items-center gap-3 rounded-lg bg-surface px-4 py-3 text-left transition-colors hover:bg-surface-2 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
          >
            <PlayCircleIcon weight="fill" className="size-7 shrink-0 text-brand" />
            <span className="min-w-0">
              <span className="block text-sm font-medium text-foreground">First time? Watch the story</span>
              <span className="block text-xs text-fg-3">Three minutes, narrated: the whole day across all seven seats. You can stop at any point and explore.</span>
            </span>
          </button>

          {notice && (
            <div className="mt-5 flex items-start gap-2 rounded-md border border-warn/30 bg-warn-soft px-3 py-2.5 text-sm text-foreground">
              <WarningCircleIcon className="mt-0.5 size-4 shrink-0 text-warn" />
              {notice}
            </div>
          )}

          {start.isError && (
            <div className="mt-5 flex items-start gap-2 rounded-md border border-danger/30 bg-danger-soft px-3 py-2.5 text-sm text-foreground">
              <WarningCircleIcon className="mt-0.5 size-4 shrink-0 text-danger" />
              {start.error instanceof Error ? start.error.message : "Couldn't start a session."}
            </div>
          )}

          <ul className="mt-6 flex flex-col gap-2" aria-label="Personas">
            {isLoading &&
              Array.from({ length: 6 }, (_, i) => (
                <li key={i}>
                  <Skeleton className="h-[70px] rounded-lg" />
                </li>
              ))}
            {personas?.map((p, i) => (
              <PersonaRow
                key={p.id}
                persona={p}
                index={i}
                pending={start.isPending && start.variables?.id === p.id}
                disabled={start.isPending}
                onPick={() => start.mutate(p)}
              />
            ))}
          </ul>

          {isError && (
            <div className="mt-6 rounded-lg border border-border bg-surface p-5">
              <div className="flex items-center gap-2 font-medium text-foreground">
                <WarningCircleIcon className="size-4 text-danger" /> The PartsPilot server isn't reachable
              </div>
              <p className="mt-1 text-sm text-fg-3">Start the backend, then try again.</p>
              <Button variant="outline" size="sm" className="mt-3" onClick={() => refetch()}>
                Try again
              </Button>
            </div>
          )}

          <p className="mt-6 hidden text-xs text-fg-4 sm:block">
            Tip: press <Kbd>1</Kbd>–<Kbd>{personas?.length ?? 6}</Kbd> to pick a seat.
          </p>
        </div>
      </section>
    </div>
  )
}

export function StartPage() {
  return (
    <ReducedMotion>
      <StartPageScreen />
    </ReducedMotion>
  )
}
