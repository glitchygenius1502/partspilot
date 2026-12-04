import { ArrowUpIcon, ArrowsLeftRightIcon, ClockIcon, MagnifyingGlassIcon, WarningIcon, WaveformIcon } from "@phosphor-icons/react"
import { useEffect, useMemo, useState } from "react"
import { Link } from "react-router"

import { LogoMark } from "@/components/brand/Logo"
import { LangSwitch } from "@/components/common/LangSwitch"
import { QueryError } from "@/components/common/QueryError"
import { ReconnectBanner } from "@/components/common/ReconnectBanner"
import { StatusDot } from "@/components/common/StatusDot"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import { AgentCardView } from "@/features/agent/AgentCards"
import { BigMic } from "@/features/agent/Voice"
import { RichText } from "@/features/agent/RichText"
import { ask, useAgent, useAgentStatus } from "@/lib/agent"
import type { LotCar, LotStage } from "@/lib/api/types"
import { LANGS, useT, type Key } from "@/lib/i18n"
import { useLive } from "@/lib/live"
import { useLiveConnection } from "@/lib/liveConnection"
import { STAGE, useLot } from "@/lib/lot"
import { useSession } from "@/lib/session"
import { fmtClock } from "@/lib/time"
import { cn } from "@/lib/utils"
import { configureVoice, sendVoiceText, setVoiceLang, useVoice, voiceConnected } from "@/lib/voice"
import { ReducedMotion } from "@/components/common/ReducedMotion"

import { CarSheet } from "./CarSheet"
import { LotMap, StageLegend } from "./LotMap"

type T = (key: Key, vars?: Record<string, string | number>) => string

function matches(car: LotCar, q: string): boolean {
  const hay = `${car.stock_no} ${car.vin} ${car.label} ${car.color} ${car.place}`.toLowerCase()
  return q
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean)
    .every((w) => hay.includes(w))
}

function CarRow({ car, t, onOpen }: { car: LotCar; t: T; onOpen: () => void }) {
  return (
    <li>
      <button
        type="button"
        onClick={onOpen}
        className="flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-left transition-colors hover:bg-surface-2 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
      >
        <span className="w-14 shrink-0 font-mono text-sm font-medium text-foreground">{car.stock_no}</span>
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm text-fg-2">
            {car.label}
            {car.color && <span className="text-fg-3"> · {car.color}</span>}
          </span>
          <span className="mt-0.5 flex items-center gap-1.5 text-xs text-fg-3">
            <StatusDot tone={STAGE[car.stage as LotStage].tone} />
            {t(`lot.stage.${car.stage}` as Key)}
            <span className="text-fg-4">·</span>
            {car.seen_days_ago === 0 ? t("lot.seenToday") : t("lot.seenDays", { n: car.seen_days_ago })}
          </span>
        </span>
        <span className="shrink-0 font-mono text-sm text-foreground tabular">{car.place}</span>
      </button>
    </li>
  )
}

function phaseKey(phase: string): Key {
  return phase === "listening" ? "voice.listening" : phase === "thinking" ? "voice.thinking" : phase === "speaking" ? "voice.speaking" : phase === "connecting" ? "voice.connecting" : "voice.idle"
}

/** The lot associate's phone: walk the rows, say what each car needs, find any car in seconds. */
function LotPageScreen() {
  useLiveConnection()
  const persona = useSession((s) => s.persona)
  const storeId = persona?.store_id ?? "downtown"
  const { data: view, isLoading, isError, error, refetch } = useLot(storeId)
  const clock = useLive((s) => s.clock)
  const { lang, t } = useT("en")
  const { data: status } = useAgentStatus(true)
  const turns = useAgent((s) => s.turns)
  const busy = useAgent((s) => s.busy)
  const phase = useVoice((s) => s.phase)
  const heard = useVoice((s) => s.heard)
  const armed = useVoice((s) => s.armed)
  const [query, setQuery] = useState("")
  const [text, setText] = useState("")
  const [open, setOpen] = useState<string | null>(null)

  useEffect(() => {
    configureVoice({ onCard: () => {}, view: () => "lot", live: status?.voice_live ?? true })
  }, [status?.voice_live])
  useEffect(() => setVoiceLang(LANGS.find((l) => l.id === lang)?.speech ?? "en-US"), [lang])

  const cars = useMemo(() => view?.cars ?? [], [view])
  const stock = cars.filter((c) => c.kind !== "service")
  const found = query.trim().length >= 2 ? stock.filter((c) => matches(c, query.trim())).slice(0, 6) : []
  const needsWork = stock.filter((c) => c.stage === "needs_recon")
  const car = cars.find((c) => c.stock_no === open) ?? null
  const recent = turns.slice(-1)

  const send = () => {
    const q = text.trim()
    if (!q || busy) return
    setText("")
    if (voiceConnected() && sendVoiceText(q)) return
    void ask(q, "lot", () => {})
  }

  return (
    <div className="min-h-dvh bg-background">
      <header className="sticky top-0 z-20 border-b border-[var(--glass-line)] bg-surface/75 backdrop-blur-xl">
        <div className="mx-auto flex h-14 max-w-md items-center gap-3 px-4">
          <span
            aria-hidden="true"
            className="grid size-9 shrink-0 place-items-center rounded-full bg-[color-mix(in_oklab,var(--chart-5)_20%,var(--surface))] font-mono text-xs font-semibold text-[color-mix(in_oklab,var(--chart-5)_55%,var(--foreground))] ring-2 ring-background"
          >
            {persona ? persona.name.split(" ").map((w) => w[0]).join("").slice(0, 2) : <LogoMark className="size-5" />}
          </span>
          <div className="min-w-0 flex-1 leading-tight">
            <div className="truncate text-sm font-semibold text-foreground">{persona?.name.split(" ")[0] ?? "…"}</div>
            <div className="truncate text-2xs text-fg-3">
              {t("lot.title")} · {view ? t("lot.cars", { n: view.summary.total }) : "…"}
            </div>
          </div>
          <span className="flex items-center gap-1 rounded-full bg-surface-2 px-2 py-1 font-mono text-xs text-fg-2 tabular" aria-label="Shop time">
            <ClockIcon className="size-4 text-fg-3" aria-hidden="true" />
            {fmtClock(clock || 0)}
          </span>
          <LangSwitch />
          <Link to="/start" className="text-fg-3 hover:text-foreground" aria-label={t("tech.switch")} title={t("tech.switch")}>
            <ArrowsLeftRightIcon className="size-5" />
          </Link>
        </div>
      </header>
      <ReconnectBanner />

      <main className="mx-auto max-w-md space-y-6 px-4 pt-4 pb-16">
        <section
          data-tour="lot-log"
          aria-labelledby="log-h"
          className="relative overflow-hidden rounded-2xl border border-border bg-surface px-4 pt-4 pb-4 shadow-[0_20px_50px_-24px_rgb(0_0_0/0.6)]"
        >
          <span
            aria-hidden="true"
            className="pointer-events-none absolute inset-x-0 top-0 h-40 bg-[radial-gradient(100%_100%_at_50%_0%,color-mix(in_oklab,var(--ai-1)_16%,transparent),transparent_70%)]"
          />
          <h1 id="log-h" className="text-2xs font-medium tracking-wide text-fg-3 uppercase">
            {t("lot.log")}
          </h1>
          <div className="flex flex-col items-center gap-3 py-3">
            <BigMic label={t("lot.hold")} />
            <p className="text-sm font-medium text-foreground" aria-live="polite">
              {t(phaseKey(phase))}
            </p>
            <p className={cn("min-h-5 text-center text-sm text-fg-2", !heard && "text-fg-4 italic")}>{heard ? `“${heard}”` : `“${t("lot.example")}”`}</p>
            {armed && (
              <div className="ring-ai w-full rounded-md px-3 py-2 text-xs">
                <span className="font-medium text-foreground">{t("lot.say")}</span>
                <span className="block truncate text-fg-2">{armed.label}</span>
              </div>
            )}
          </div>
          {recent.map((turn) => (
            <div key={turn.id} className="space-y-2 border-t border-border pt-3">
              <p className="flex items-start gap-1.5 text-sm text-fg-2">
                {turn.via === "voice" && <WaveformIcon className="mt-0.5 size-4 shrink-0 text-fg-3" aria-label="Spoken" />}
                <span>{turn.user || "…"}</span>
              </p>
              {turn.reply && (
                <div className="text-sm leading-relaxed text-foreground">
                  <RichText text={turn.reply} />
                </div>
              )}
              {turn.cards.map((c, i) => (
                <AgentCardView key={i} card={c} onOpenPlan={() => {}} />
              ))}
            </div>
          ))}
          <form
            className="mt-3 flex gap-2"
            onSubmit={(e) => {
              e.preventDefault()
              send()
            }}
          >
            <Input value={text} onChange={(e) => setText(e.target.value.slice(0, 280))} placeholder={`${t("lot.typed")}…`} aria-label={t("lot.typed")} className="h-11" />
            <Button type="submit" size="icon" className="size-11" aria-label={t("lot.send")} disabled={!text.trim() || busy}>
              <ArrowUpIcon weight="bold" />
            </Button>
          </form>
        </section>

        <section data-tour="lot-find" aria-labelledby="find-h">
          <h2 id="find-h" className="mb-2 text-2xs font-medium tracking-wide text-fg-3 uppercase">
            {t("lot.find")}
          </h2>
          <div className="relative">
            <MagnifyingGlassIcon className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-fg-3" />
            <Input value={query} onChange={(e) => setQuery(e.target.value.slice(0, 40))} placeholder={t("lot.findHint")} aria-label={t("lot.find")} className="h-11 pl-9" />
          </div>
          {query.trim().length >= 2 && (
            <ul className="-mx-3 mt-1">
              {found.length ? found.map((c) => <CarRow key={c.stock_no} car={c} t={t} onOpen={() => setOpen(c.stock_no)} />) : <li className="px-3 py-3 text-sm text-fg-3">{t("lot.noResults")}</li>}
            </ul>
          )}
        </section>

        {isError ? (
          <QueryError what="the lot" error={error} onRetry={() => void refetch()} />
        ) : isLoading || !view ? (
          <Skeleton className="h-64 rounded-xl" />
        ) : (
          <>
            {view.summary.not_seen.length > 0 && (
              <section aria-labelledby="unseen-h">
                <h2 id="unseen-h" className="flex items-center gap-1.5 text-2xs font-medium tracking-wide text-warn uppercase">
                  <WarningIcon className="size-3.5" /> {t("lot.toCheck", { n: 7 })}
                </h2>
                <p className="mb-1 text-xs text-fg-3">{t("lot.toCheckHint")}</p>
                <ul className="-mx-3">
                  {view.summary.not_seen.map((c) => (
                    <CarRow key={c.stock_no} car={c} t={t} onOpen={() => setOpen(c.stock_no)} />
                  ))}
                </ul>
              </section>
            )}
            {needsWork.length > 0 && (
              <section aria-labelledby="work-h">
                <h2 id="work-h" className="mb-1 text-2xs font-medium tracking-wide text-fg-3 uppercase">
                  {t("lot.needsWork")}
                </h2>
                <ul className="-mx-3">
                  {needsWork.map((c) => (
                    <CarRow key={c.stock_no} car={c} t={t} onOpen={() => setOpen(c.stock_no)} />
                  ))}
                </ul>
              </section>
            )}
            <section data-tour="lot-map" aria-labelledby="map-h" className="space-y-3">
              <h2 id="map-h" className="text-2xs font-medium tracking-wide text-fg-3 uppercase">
                {t("lot.map")}
              </h2>
              <LotMap view={view} selected={open} onSelect={(c) => setOpen(c.stock_no)} compact zoneLabel={(z, _name, n) => `${t(`lot.zone.${z}` as Key)} · ${n}`} />
              <StageLegend stages={["front_line", "needs_recon", "recon_queued", "in_recon", "waiting_parts", "sold"]} label={(s) => t(`lot.stage.${s}` as Key)} />
            </section>
            {view.recent.length > 0 && (
              <section aria-labelledby="recent-h">
                <h2 id="recent-h" className="mb-1 text-2xs font-medium tracking-wide text-fg-3 uppercase">
                  {t("lot.recent")}
                </h2>
                <ol className="space-y-1.5 text-xs">
                  {view.recent.slice(0, 6).map((n, i) => (
                    <li key={i} className="flex gap-2">
                      <span className="w-16 shrink-0 font-mono text-fg-3 tabular">{n.t >= 0 ? fmtClock(n.t) : "yesterday"}</span>
                      <span className="min-w-0 text-fg-2">{n.text}</span>
                    </li>
                  ))}
                </ol>
              </section>
            )}
          </>
        )}
      </main>
      <CarSheet car={car} view={view} storeId={storeId} onClose={() => setOpen(null)} t={t} />
    </div>
  )
}

export function LotPage() {
  return (
    <ReducedMotion>
      <LotPageScreen />
    </ReducedMotion>
  )
}
