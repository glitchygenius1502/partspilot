import {
  ArrowsLeftRightIcon,
  BarcodeIcon,
  CarIcon,
  CheckCircleIcon,
  ClockIcon,
  GlobeIcon,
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
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Skeleton } from "@/components/ui/skeleton"
import { configureVoice, setVoiceLang } from "@/lib/voice"
import { useAgentStatus } from "@/lib/agent"
import { ApiError } from "@/lib/api/client"
import type { TechJob, TechNext, TechPart } from "@/lib/api/types"
import { LANGS, useLang, useT, type Key, type Lang } from "@/lib/i18n"
import { useLive } from "@/lib/live"
import { useLiveConnection } from "@/lib/liveConnection"
import { useQueryClient } from "@tanstack/react-query"
import { useSession } from "@/lib/session"
import { techKey, useBinEmpty, useJobAction, useTechDay } from "@/lib/tech"
import { fmtClock, fmtRange } from "@/lib/time"
import { ReconnectBanner } from "@/components/common/ReconnectBanner"
import { QueryError } from "@/components/common/QueryError"
import { cn } from "@/lib/utils"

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
    empty.mutate(part.part_no, {
      onSuccess: () => toast(t("part.binEmptyDone", { bin: part.bin ?? "" })),
      onError: (e) => toast.error(e instanceof ApiError ? e.detail : String(e)),
    })
  return (
    <li className="flex items-start gap-3 py-2">
      <PackageIcon className="mt-0.5 size-4 shrink-0 text-fg-3" aria-hidden="true" />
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
          <span className={cn("flex items-center gap-1 [&_svg]:size-3.5", chip.tone)}>
            {chip.icon}
            {chip.text}
          </span>
          {canFlag && part.state === "staged" && part.bin && (
            <button type="button" className="text-fg-3 underline-offset-2 hover:text-danger hover:underline" disabled={empty.isPending} onClick={flag}>
              {t("part.binEmpty")}
            </button>
          )}
        </div>
      </div>
    </li>
  )
}

function JobCard({ job, t, onScan, onReport }: { job: TechJob; t: T; onScan: () => void; onReport: () => void }) {
  const start = useJobAction("start")
  const finish = useJobAction("finish")
  const busy = start.isPending || finish.isPending
  const go = (kind: "start" | "finish") =>
    (kind === "start" ? start : finish).mutate(job.ro_id, {
      onSuccess: () => toast.success(t(kind === "start" ? "tech.started" : "tech.finished", { ro: job.ro_number })),
      onError: (e) =>
        toast.error(t(kind === "start" ? "tech.cantStart" : "tech.cantFinish"), { description: e instanceof ApiError ? e.detail : undefined }),
    })
  const risk = job.risk === "red" ? "bg-danger" : job.risk === "amber" ? "bg-warn" : null
  return (
    <article className="overflow-hidden rounded-xl border border-border bg-surface shadow-panel" aria-label={`RO ${job.ro_number}`}>
      <div className="px-4 pt-4">
        <div className="flex items-center gap-2">
          <span className={cn("rounded-sm px-1.5 py-0.5 text-2xs font-medium", STATUS_TONE[job.status])}>{t(`status.${job.status}` as Key)}</span>
          {job.waiter && <span className="text-2xs text-fg-3">{t("tech.waiter")}</span>}
          {risk && <span className={cn("ml-auto size-2 rounded-full", risk)} aria-label={`risk ${job.risk}`} />}
        </div>
        <div className="mt-2 flex items-baseline justify-between gap-3">
          <h2 className="font-mono text-2xl font-semibold tracking-tight text-foreground tabular">RO {job.ro_number}</h2>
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
        <p className="mt-3 rounded-md bg-surface-2 px-3 py-2 text-sm font-medium text-foreground">{nextText(job.next, t)}</p>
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
            <Button size="lg" className="h-12 text-base" disabled={busy} onClick={() => go("start")} data-primary-action>
              <PlayIcon weight="fill" /> {t("tech.start")}
            </Button>
          )}
          {job.can_finish && (
            <Button size="lg" className="h-12 text-base" disabled={busy} onClick={() => go("finish")} data-primary-action>
              <CheckCircleIcon weight="fill" /> {t("tech.finish")}
            </Button>
          )}
          <div className="grid grid-cols-2 gap-2">
            <Button size="lg" variant="outline" className="h-12" onClick={onScan}>
              <BarcodeIcon /> {t("tech.scan")}
            </Button>
            <Button size="lg" variant="outline" className="ring-ai h-12 border-transparent" onClick={onReport}>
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
        className="flex w-full items-start gap-3 rounded-lg px-3 py-3 text-left transition-colors hover:bg-surface-2 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
      >
        <span className="w-16 shrink-0 font-mono text-sm text-fg-2 tabular">{job.start != null ? fmtClock(job.start) : "—"}</span>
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

function LangSwitch() {
  const { lang } = useT()
  const setLang = useLang((s) => s.setLang)
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="ghost" size="sm" className="gap-1 px-2 font-mono text-xs" aria-label="Language">
          <GlobeIcon className="size-4" /> {LANGS.find((l) => l.id === lang)?.label}
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        <DropdownMenuRadioGroup value={lang} onValueChange={(v) => setLang(v as Lang)}>
          {LANGS.map((l) => (
            <DropdownMenuRadioItem key={l.id} value={l.id}>
              {l.name}
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

/** The technician's phone: today's jobs, start and finish, scan to confirm, report hands-free. */
export function TechPage() {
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
      <header className="sticky top-0 z-20 border-b border-border bg-surface/90 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-md items-center gap-3 px-4">
          <LogoMark className="size-7" />
          <div className="min-w-0 flex-1 leading-tight">
            <div className="truncate text-sm font-semibold text-foreground">{day?.name.split(" ")[0] ?? "…"}</div>
            <div className="truncate text-2xs text-fg-3">
              {day?.bay_name}
              {day && ` · ${t("tech.shift", { start: fmtClock(day.shift_start), end: fmtClock(day.shift_end) })}`}
            </div>
          </div>
          <span className="flex items-center gap-1 font-mono text-sm text-fg-2 tabular" aria-label="Shop time">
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
                <ol className="-mx-3">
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
