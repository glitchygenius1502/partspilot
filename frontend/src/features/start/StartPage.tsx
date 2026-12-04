import {
  ArrowCounterClockwiseIcon,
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
import { useEffect, useState } from "react"
import { Link, useNavigate } from "react-router"

import { homeFor } from "@/app/nav"
import { AiMark } from "@/components/brand/AiMark"
import { Aurora, Grid } from "@/components/brand/Backdrop"
import { Wordmark } from "@/components/brand/Logo"
import { Button } from "@/components/ui/button"
import { Kbd } from "@/components/ui/kbd"
import { Skeleton } from "@/components/ui/skeleton"
import { api, ApiError } from "@/lib/api/client"
import type { Persona, Role, SessionOut } from "@/lib/api/types"
import { usePersonas } from "@/lib/queries"
import { isSessionLive, useSession } from "@/lib/session"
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

const ROLE_TINT: Record<Role, string> = {
  service_manager: "var(--chart-1)",
  parts_manager: "var(--chart-2)",
  advisor: "var(--chart-4)",
  technician: "var(--chart-3)",
  lot_associate: "var(--chart-5)",
  customer: "var(--ai-4)",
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
  const tint = ROLE_TINT[persona.role]
  return (
    <motion.li
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ delay: 0.05 + index * 0.045, duration: 0.35, ease: [0.16, 1, 0.3, 1] }}
    >
      <button
        type="button"
        onClick={onPick}
        disabled={disabled}
        style={{ ["--tint" as string]: tint }}
        className={cn(
          "group relative flex w-full items-center gap-4 overflow-hidden rounded-xl border border-border bg-surface/80 px-4 py-3.5 text-left transition-[border-color,background-color,box-shadow,transform] duration-200",
          "hover:-translate-y-px hover:border-[color-mix(in_oklab,var(--tint)_55%,transparent)] hover:shadow-[0_10px_30px_-14px_var(--tint)] focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
          "disabled:cursor-default disabled:hover:translate-y-0",
          pending && "border-brand/60 bg-brand-soft"
        )}
      >
        {/* a wash of the seat's colour from the left, stronger on hover */}
        <span aria-hidden="true" className="pointer-events-none absolute inset-y-0 left-0 w-40 bg-[linear-gradient(90deg,color-mix(in_oklab,var(--tint)_10%,transparent),transparent)] opacity-70 transition-opacity group-hover:opacity-100" />
        <span className="relative grid size-10 shrink-0 place-items-center rounded-lg border border-[color-mix(in_oklab,var(--tint)_35%,transparent)] bg-[color-mix(in_oklab,var(--tint)_14%,var(--surface))] text-[var(--tint)]">
          <RoleIcon className="size-5" weight="duotone" />
        </span>
        <span className="relative min-w-0 flex-1">
          <span className="flex flex-wrap items-baseline gap-x-2">
            <span className="font-semibold text-foreground">{persona.name}</span>
            <span className="text-sm text-fg-3">
              {persona.title} · {STORE_LABEL[persona.store_id] ?? persona.store_id}
            </span>
          </span>
          <span className="mt-0.5 line-clamp-2 block text-sm text-fg-3">{persona.description}</span>
        </span>
        {pending ? (
          <span className="relative flex items-center gap-2 text-sm text-brand-ink">
            <SpinnerIcon className="size-4 animate-spin" /> Preparing the day
          </span>
        ) : (
          <span className="relative flex items-center gap-3">
            <Kbd className="hidden opacity-70 group-hover:opacity-100 sm:inline-flex">{index + 1}</Kbd>
            <ArrowRightIcon className="size-4 text-fg-4 transition-transform group-hover:translate-x-1 group-hover:text-foreground" />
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
  const live = useSession((s) => (isSessionLive(s) ? s.persona : null))
  const [confirmStory, setConfirmStory] = useState(false)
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
        <Aurora intensity={0.85} />
        <Grid />
        <div className="relative flex flex-1 flex-col px-12 py-10">
          <Link to="/" aria-label="PartsPilot home" className="w-fit rounded-md focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
            <Wordmark className="text-lg" />
          </Link>
          <div className="mt-auto mb-auto max-w-md pt-16">
            <p className="mb-4 inline-flex items-center gap-2 text-sm text-fg-3">
              <AiMark className="size-3.5" /> Service Parts Shortage Resolver
            </p>
            <h1 className="text-[clamp(2.75rem,4.2vw,4rem)] leading-[0.98] font-semibold tracking-[-0.045em] text-balance text-foreground">
              Keep <span className="text-grad">every bay</span> earning.
            </h1>
            <p className="mt-4 text-base leading-relaxed text-fg-2">
              PartsPilot spots the missing part before the car is on the lift, finds it across the dealer
              group, and re-plans the shop so no bay sits idle. You stay in control of every decision.
            </p>
          </div>
          <div className="glass relative rounded-2xl p-5">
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
          <Link to="/" aria-label="PartsPilot home" className="inline-block rounded-md focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
            <Wordmark className="text-lg" />
          </Link>
        </div>
        <div className="mx-auto my-auto w-full max-w-xl pt-10 lg:pt-0">
          <h2 className="text-3xl font-semibold tracking-[-0.03em] text-foreground">Choose a seat</h2>
          <p className="mt-1.5 text-sm text-fg-3">
            {live
              ? "Picking a seat below starts a fresh day. To keep your day, continue it."
              : "Everyone shares the same simulated day. You can switch seats at any time."}
          </p>
          {live && (
            <button
              type="button"
              onClick={() => navigate(homeFor(live.role))}
              className="group mt-5 flex w-full items-center gap-3.5 rounded-xl border border-brand/50 bg-brand-soft px-4 py-3.5 text-left transition-[background-color,box-shadow] hover:shadow-[0_10px_34px_-14px_var(--brand)] focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
            >
              <span className="grid size-10 shrink-0 place-items-center rounded-lg bg-surface text-brand-ink">
                <ArrowCounterClockwiseIcon className="size-5" />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block text-sm font-medium text-foreground">Continue your day as {live.name}</span>
                <span className="block text-xs text-fg-3">{live.title} · everything you did is still there</span>
              </span>
              <ArrowRightIcon className="size-4 text-fg-3 transition-transform group-hover:translate-x-1" />
            </button>
          )}
          <button
            type="button"
            onClick={() => (live && !confirmStory ? setConfirmStory(true) : requestStory())}
            className="ring-ai group mt-5 flex w-full items-center gap-3.5 rounded-xl bg-surface px-4 py-3.5 text-left transition-[background-color,box-shadow] hover:bg-surface-2 hover:shadow-[0_10px_34px_-14px_var(--ai-2)] focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
          >
            <span className="relative grid size-10 shrink-0 place-items-center">
              <span aria-hidden="true" className="absolute inset-0 rounded-full bg-brand/25 motion-safe:animate-ping [animation-duration:2.4s]" />
              <PlayCircleIcon weight="fill" className="relative size-10 text-brand transition-transform group-hover:scale-105" />
            </span>
            <span className="min-w-0">
              <span className="block text-sm font-medium text-foreground">First time? Watch the story</span>
              <span className="block text-xs text-fg-3">Three minutes, narrated: the whole day across all seven seats. You can stop at any point and explore.</span>
            </span>
          </button>
          {confirmStory && (
            <div role="alert" className="mt-2 flex flex-wrap items-center gap-2 rounded-md border border-warn/30 bg-warn-soft px-3 py-2 text-sm text-foreground">
              <WarningCircleIcon className="size-4 shrink-0 text-warn" />
              <span className="min-w-0 flex-1">The story starts a fresh day. Your current day ends.</span>
              <Button size="xs" onClick={() => {
                  setConfirmStory(false)
                  requestStory()
                }}>
                Play the story
              </Button>
              <Button size="xs" variant="ghost" onClick={() => setConfirmStory(false)}>
                Keep my day
              </Button>
            </div>
          )}

          {notice && (
            <div className="mt-5 flex items-start gap-2 rounded-md border border-warn/30 bg-warn-soft px-3 py-2.5 text-sm text-foreground">
              <WarningCircleIcon className="mt-0.5 size-4 shrink-0 text-warn" />
              {notice}
            </div>
          )}

          {start.isError && (
            <div className="mt-5 flex items-start gap-2 rounded-md border border-danger/30 bg-danger-soft px-3 py-2.5 text-sm text-foreground">
              <WarningCircleIcon className="mt-0.5 size-4 shrink-0 text-danger" />
              {start.error instanceof ApiError && start.error.status < 500
                ? start.error.detail
                : "Couldn't start a demo day. The server may be restarting; try again in a moment."}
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
