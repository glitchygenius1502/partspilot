import {
  ArrowCircleRightIcon,
  ArrowsLeftRightIcon,
  ProhibitIcon,
  BarcodeIcon,
  CarIcon,
  CheckCircleIcon,
  ClockIcon,
  HandIcon,
  MapPinIcon,
  PackageIcon,
  PlayIcon,
  SealCheckIcon,
  TruckIcon,
  UserIcon,
  WarningIcon,
} from "@phosphor-icons/react"
import { useCallback, useEffect, useState } from "react"
import { Link } from "react-router"
import { toast } from "sonner"

import { AiMark } from "@/components/brand/AiMark"
import { LogoMark } from "@/components/brand/Logo"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { configureVoice, setVoiceLang } from "@/lib/voice"
import { useAgentStatus } from "@/lib/agent"
import { ApiError } from "@/lib/api/client"
import type { TechJob, TechNext, TechPart } from "@/lib/api/types"
import { LANGS, useT, type Key, type Lang } from "@/lib/i18n"
import { useLive } from "@/lib/live"
import { useLiveConnection } from "@/lib/liveConnection"
import { whenDone } from "@/lib/mutation"
import { useQueryClient } from "@tanstack/react-query"
import { useSession } from "@/lib/session"
import { techKey, useBinEmpty, useJobAction, useTechDay } from "@/lib/tech"
import { fmtClock, fmtRange } from "@/lib/time"
import { LangSwitch } from "@/components/common/LangSwitch"
import { ReconnectBanner } from "@/components/common/ReconnectBanner"
import { QueryError } from "@/components/common/QueryError"
import { cn } from "@/lib/utils"
import { ReducedMotion } from "@/components/common/ReducedMotion"

import { ReportSheet } from "./ReportSheet"
import { ScanSheet } from "./ScanSheet"

type T = (key: Key, vars?: Record<string, string | number>) => string

function nextText(n: TechNext, t: T): string {
  const at = n.at != null ? fmtClock(n.at) : ""
  const part = (n.part ?? "").toLowerCase()
  const line = (n.line ?? "").toLowerCase()
  const text = t(`next.${n.kind}` as Key, { at, part, line, bins: n.bins.join(", ") })
  return n.pinned ? `${text} ${t("next.pinned")}` : text
}

const STATUS_TONE: Record<string, string> = {
  scheduled: "bg-surface-2 text-fg-2",
  checked_in: "bg-info-soft text-info",
  in_progress: "bg-ok-soft text-ok",
  waiting_on_parts: "bg-warn-soft text-warn",
  done: "bg-surface-2 text-fg-3",
}

function PartRow({ part, roId, t, canFlag }: { part: TechPart; roId: string; t: T; canFlag: boolean }) {
  const empty = useBinEmpty(roId)
  const chip =
    part.state === "in_hand"
      ? { icon: <HandIcon />, text: t("part.in_hand"), tone: "text-ok" }
      : part.state === "staged"
        ? { icon: <MapPinIcon />, text: t("part.staged", { bin: part.bin ?? "" }), tone: "text-foreground" }
        : part.state === "on_order"
          ? { icon: <TruckIcon />, text: t("part.on_order", { at: part.eta != null ? fmtClock(part.eta) : "" }), tone: "text-warn" }
          : part.state === "waiting_ok"
            ? { icon: <UserIcon />, text: t("part.waiting_ok"), tone: "text-fg-3" }
            : { icon: <WarningIcon />, text: t("part.short"), tone: "text-danger" }
  const flag = () =>
    whenDone(
      empty.mutateAsync(part.part_no),
      () => toast(t("part.binEmptyDone", { bin: part.bin ?? "" })),
      (e) => toast.error(e instanceof ApiError ? e.detail : String(e))
    )
  return (
    <li className="flex items-start gap-3 py-2">
      <span className="mt-0.5 grid size-7 shrink-0 place-items-center rounded-lg bg-surface-2 text-fg-2" aria-hidden="true">
        <PackageIcon className="size-4" />
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex items-baseline gap-2">
          <span className="truncate text-sm text-foreground">
            {part.qty > 1 && <span className="font-mono tabular">{part.qty}× </span>}
            {part.description}
          </span>
          {part.verified && (
            <span className="flex shrink-0 items-center gap-0.5 text-2xs text-ok">
              <SealCheckIcon weight="fill" className="size-3.5" /> {t("part.verified")}
            </span>
          )}
        </div>
        <div className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
          <span className="font-mono text-fg-3">{part.part_no}</span>
          <span
            className={cn(
              "flex items-center gap-1 rounded-full px-1.5 py-px font-medium [&_svg]:size-3.5",
              chip.tone,
              chip.tone === "text-ok" ? "bg-ok-soft" : chip.tone === "text-warn" ? "bg-warn-soft" : chip.tone === "text-danger" ? "bg-danger-soft" : "bg-surface-2"
            )}
          >
            {chip.icon}
            {chip.text}
          </span>
        </div>
      </div>
      {canFlag && part.state === "staged" && part.bin && (
        <button
          type="button"
          className="mt-0.5 grid size-8 shrink-0 place-items-center rounded-lg text-fg-4 transition-colors hover:bg-danger-soft hover:text-danger focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
          disabled={empty.isPending}
          onClick={flag}
          aria-label={`${t("part.binEmpty")} ${part.bin}`}
          title={t("part.binEmpty")}
        >
          <ProhibitIcon className="size-4" />
        </button>
      )}
    </li>
  )
}

/** The job's time slot, with where the shop clock is in it. */
function SlotBar({ start, end }: { start: number; end: number }) {
  const clock = useLive((s) => s.clock)
  const done = end > start ? Math.max(0, Math.min(1, (clock - start) / (end - start))) : 0
  return (
    <div className="relative mt-3" aria-hidden="true">
      <div className="h-1.5 overflow-hidden rounded-full bg-surface-3">
        <div className="h-full rounded-full bg-[linear-gradient(90deg,var(--grad-1),var(--grad-2))] transition-[width] duration-700" style={{ width: `${done * 100}%` }} />
      </div>
      <div className="mt-1 flex justify-between font-mono text-[0.625rem] text-fg-4 tabular">
        <span>{fmtClock(start)}</span>
        <span>{fmtClock(end)}</span>
      </div>
    </div>
  )
}

function JobCard({ job, t, onScan, onReport }: { job: TechJob; t: T; onScan: () => void; onReport: () => void }) {
  const start = useJobAction("start")
  const finish = useJobAction("finish")
  const busy = start.isPending || finish.isPending
  const go = (kind: "start" | "finish") =>
    whenDone(
      (kind === "start" ? start : finish).mutateAsync(job.ro_id),
      () => toast.success(t(kind === "start" ? "tech.started" : "tech.finished", { ro: job.ro_number })),
      (e) => toast.error(t(kind === "start" ? "tech.cantStart" : "tech.cantFinish"), { description: e instanceof ApiError ? e.detail : undefined })
    )
  const risk = job.risk === "red" ? "bg-danger" : job.risk === "amber" ? "bg-warn" : null
  return (
    <article
      data-tour="tech-job"
      className="overflow-hidden rounded-2xl border border-border bg-surface shadow-[0_20px_50px_-24px_rgb(0_0_0/0.6)]"
      aria-label={`RO ${job.ro_number}`}
    >
      <div className="relative px-4 pt-4 pb-1">
        <span
          aria-hidden="true"
          className="pointer-events-none absolute inset-x-0 top-0 h-28 bg-[radial-gradient(120%_100%_at_0%_0%,color-mix(in_oklab,var(--brand)_16%,transparent),transparent_70%)]"
        />
        <div className="flex items-center gap-2">
          <span className={cn("relative rounded-full px-2 py-0.5 text-2xs font-semibold", STATUS_TONE[job.status])}>{t(`status.${job.status}` as Key)}</span>
          {job.waiter && <span className="text-2xs text-fg-3">{t("tech.waiter")}</span>}
          {risk && <span className={cn("ml-auto size-2 rounded-full", risk)} aria-label={`risk ${job.risk}`} />}
        </div>
        <div className="mt-2 flex items-baseline justify-between gap-3">
          <h2 className="relative font-mono text-3xl font-semibold tracking-[-0.03em] text-foreground tabular">RO {job.ro_number}</h2>
          {job.start != null && job.end != null && (
            <span className="font-mono text-sm text-fg-2 tabular">{fmtRange(job.start, job.end)}</span>
          )}
        </div>
        <p className="mt-0.5 flex items-center gap-1.5 text-sm text-fg-2">
          <CarIcon className="size-4 text-fg-3" aria-hidden="true" />
          {job.vehicle}
          {job.bay_name && <span className="text-fg-3">· {job.bay_name}</span>}
          <span className="text-fg-3">· {t("tech.promise", { at: fmtClock(job.promise_time) })}</span>
        </p>
        {job.start != null && job.end != null && <SlotBar start={job.start} end={job.end} />}
        <p className="mt-3 flex items-start gap-2 rounded-xl border border-brand/25 bg-brand-soft px-3 py-2.5 text-sm font-medium text-foreground">
          <ArrowCircleRightIcon weight="fill" className="mt-px size-4 shrink-0 text-brand-ink" aria-hidden="true" />
          {nextText(job.next, t)}
        </p>
      </div>
      <ul className="mt-2 divide-y divide-border px-4">
        {job.lines.map((line) => (
          <li key={line.id} className="py-2.5">
            <div className="flex items-baseline justify-between gap-2">
              <span className="text-sm font-medium text-foreground">
                {line.description}
                {line.found_mid_repair && <span className="ml-2 rounded-sm bg-warn-soft px-1 py-px text-2xs font-medium text-warn">{t("tech.newWork")}</span>}
              </span>
              <span className="shrink-0 font-mono text-xs text-fg-3 tabular">{t("tech.hours", { h: line.hours.toFixed(1) })}</span>
            </div>
            {line.parts.length > 0 && (
              <ul className="mt-0.5">
                {line.parts.map((p) => (
                  <PartRow key={p.part_no} part={p} roId={job.ro_id} t={t} canFlag={job.status !== "done"} />
                ))}
              </ul>
            )}
          </li>
        ))}
      </ul>
      {job.status !== "done" && (
        <div className="grid gap-2 border-t border-border bg-background/40 p-3">
          {job.can_start && (
            <Button size="lg" className="h-12 rounded-xl text-base shadow-[0_10px_30px_-12px_var(--brand)]" disabled={busy} onClick={() => go("start")} data-primary-action>
              <PlayIcon weight="fill" /> {t("tech.start")}
            </Button>
          )}
          {job.can_finish && (
            <Button size="lg" className="h-12 rounded-xl text-base shadow-[0_10px_30px_-12px_var(--brand)]" disabled={busy} onClick={() => go("finish")} data-primary-action>
              <CheckCircleIcon weight="fill" /> {t("tech.finish")}
            </Button>
          )}
          <div className="grid grid-cols-2 gap-2">
            <Button data-tour="tech-scan" size="lg" variant="outline" className="h-12 rounded-xl" onClick={onScan}>
              <BarcodeIcon /> {t("tech.scan")}
            </Button>
            <Button data-tour="tech-report" size="lg" variant="outline" className="ring-ai h-12 rounded-xl border-transparent" onClick={onReport}>
              <AiMark className="size-4" /> {t("tech.report")}
            </Button>
          </div>
        </div>
      )}
    </article>
  )
}

function QueueRow({ job, t, onOpen }: { job: TechJob; t: T; onOpen: () => void }) {
  return (
    <li>
      <button
        type="button"
        onClick={onOpen}
        className="flex w-full items-center gap-3 rounded-xl border border-border bg-surface px-3 py-3 text-left transition-colors hover:border-border-strong hover:bg-surface-2 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
      >
        <span className="shrink-0 rounded-lg bg-surface-2 px-2 py-1 font-mono text-xs font-medium text-fg-2 tabular">{job.start != null ? fmtClock(job.start) : "—"}</span>
        <span className="min-w-0 flex-1">
          <span className="flex items-center gap-2">
            <span className="font-mono text-sm font-medium text-foreground tabular">RO {job.ro_number}</span>
            <span className="truncate text-sm text-fg-2">{job.vehicle}</span>
            {job.risk && job.risk !== "green" && (
              <span className={cn("size-1.5 shrink-0 rounded-full", job.risk === "red" ? "bg-danger" : "bg-warn")} aria-label={`risk ${job.risk}`} />
            )}
          </span>
          <span className="mt-0.5 block truncate text-xs text-fg-3">{nextText(job.next, t)}</span>
        </span>
      </button>
    </li>
  )
}

/** The technician's phone: today's jobs, start and finish, scan to confirm, report hands-free. */
function TechPageScreen() {
  const qc = useQueryClient()
  const sid = useSession((s) => s.sessionId)
  const refresh = useCallback(() => void qc.invalidateQueries({ queryKey: techKey(sid) }), [qc, sid])
  useLiveConnection(refresh)
  const { data: day, isLoading, isError, error, refetch } = useTechDay()
  const clock = useLive((s) => s.clock)
  const { lang, t } = useT((day?.languages[0] as Lang | undefined) ?? "en")
  const { data: status } = useAgentStatus(true)
  const [focus, setFocus] = useState<string | null>(null)
  const [sheet, setSheet] = useState<"scan" | "report" | null>(null)

  useEffect(() => {
    configureVoice({ onCard: () => {}, view: () => "tech", live: status?.voice_live ?? true })
  }, [status?.voice_live])
  useEffect(() => setVoiceLang(LANGS.find((l) => l.id === lang)?.speech ?? "en-US"), [lang])

  const jobs = day ? [...(day.current ? [day.current] : []), ...day.queue] : []
  const main = jobs.find((j) => j.ro_id === focus) ?? jobs[0] ?? null
  const rest = jobs.filter((j) => j !== main)

  return (
    <div className="min-h-dvh bg-background">
      <header className="sticky top-0 z-20 border-b border-[var(--glass-line)] bg-surface/75 backdrop-blur-xl">
        <div className="mx-auto flex h-14 max-w-md items-center gap-3 px-4">
          <span
            aria-hidden="true"
            className="grid size-9 shrink-0 place-items-center rounded-full bg-[color-mix(in_oklab,var(--chart-3)_20%,var(--surface))] font-mono text-xs font-semibold text-[color-mix(in_oklab,var(--chart-3)_55%,var(--foreground))] ring-2 ring-background"
          >
            {day ? day.name.split(" ").map((w) => w[0]).join("").slice(0, 2) : <LogoMark className="size-5" />}
          </span>
          <div className="min-w-0 flex-1 leading-tight">
            <div className="truncate text-sm font-semibold text-foreground">{day?.name.split(" ")[0] ?? "…"}</div>
            <div className="truncate text-2xs text-fg-3">
              {day?.bay_name}
              {day && ` · ${t("tech.shift", { start: fmtClock(day.shift_start), end: fmtClock(day.shift_end) })}`}
            </div>
          </div>
          <span className="flex items-center gap-1 rounded-full bg-surface-2 px-2 py-1 font-mono text-xs text-fg-2 tabular" aria-label="Shop time">
            <ClockIcon className="size-4 text-fg-3" aria-hidden="true" />
            {fmtClock(clock || day?.clock || 0)}
          </span>
          <LangSwitch />
          <Link to="/start" className="text-fg-3 hover:text-foreground" aria-label={t("tech.switch")} title={t("tech.switch")}>
            <ArrowsLeftRightIcon className="size-5" />
          </Link>
        </div>
      </header>
      <ReconnectBanner />

      <main className="mx-auto max-w-md space-y-6 px-4 pt-4 pb-16">
        {isError ? (
          <QueryError what="your day" error={error} onRetry={() => void refetch()} />
        ) : isLoading || !day ? (
          <div className="space-y-3">
            <Skeleton className="h-64 rounded-xl" />
            <Skeleton className="h-16 rounded-lg" />
          </div>
        ) : (
          <>
            <section aria-label={main?.status === "in_progress" || main?.pinned ? t("tech.now") : t("tech.next")}>
              <h1 className="mb-2 text-2xs font-medium tracking-wide text-fg-3 uppercase">
                {main && (main.status === "in_progress" || main.pinned) ? t("tech.now") : t("tech.next")}
              </h1>
              {main ? (
                <JobCard job={main} t={t} onScan={() => setSheet("scan")} onReport={() => setSheet("report")} />
              ) : (
                <p className="rounded-xl border border-dashed border-border px-4 py-10 text-center text-sm text-fg-3">{t("tech.noMore")}</p>
              )}
            </section>
            {rest.length > 0 && (
              <section aria-label={t("tech.later")}>
                <h2 className="mb-1 text-2xs font-medium tracking-wide text-fg-3 uppercase">{t("tech.later")}</h2>
                <ol className="space-y-2">
                  {rest.map((j) => (
                    <QueueRow key={j.ro_id} job={j} t={t} onOpen={() => setFocus(j.ro_id)} />
                  ))}
                </ol>
              </section>
            )}
            <p className="text-center text-xs text-fg-3">{t("tech.doneToday", { n: day.done.length, h: day.flagged_hours.toFixed(1) })}</p>
          </>
        )}
      </main>
      {main && <ScanSheet open={sheet === "scan"} onOpenChange={(o) => setSheet(o ? "scan" : null)} job={main} t={t} />}
      <ReportSheet open={sheet === "report"} onOpenChange={(o) => setSheet(o ? "report" : null)} roNumber={main?.ro_number} t={t} />
    </div>
  )
}

export function TechPage() {
  return (
    <ReducedMotion>
      <TechPageScreen />
    </ReducedMotion>
  )
}
