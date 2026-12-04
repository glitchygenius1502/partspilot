import { CarIcon, ChatCircleTextIcon, CheckIcon, GlobeIcon, PhoneIcon, WrenchIcon } from "@phosphor-icons/react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useCallback, useState } from "react"
import { toast } from "sonner"

import { PhoneSeatMenu } from "@/app/shell/PhoneSeatMenu"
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
import { api, ApiError } from "@/lib/api/client"
import type { CustomerStatus, StatusMessage } from "@/lib/api/types"
import { LANGS, useLang, useT, type Key, type Lang } from "@/lib/i18n"
import { useLiveConnection } from "@/lib/liveConnection"
import { useSession } from "@/lib/session"
import { fmtClockIn } from "@/lib/time"
import { ReconnectBanner } from "@/components/common/ReconnectBanner"
import { QueryError } from "@/components/common/QueryError"
import { cn } from "@/lib/utils"

type T = (key: Key, vars?: Record<string, string | number>) => string

const statusKey = (sid: string | null) => ["customer-status", sid] as const

function useStatus() {
  const sid = useSession((s) => s.sessionId)
  return useQuery({
    queryKey: statusKey(sid),
    queryFn: () => api.get<CustomerStatus>("/api/status"),
    enabled: !!sid,
    refetchInterval: 20_000,
  })
}

const STEPS = ["received", "working", "parts", "ready"] as const

function Progress({ step, t, showParts }: { step: CustomerStatus["step"]; t: T; showParts: boolean }) {
  const steps = STEPS.filter((s) => s !== "parts" || showParts)
  const at = steps.indexOf(step === "parts" && !showParts ? "working" : step)
  return (
    <ol className="flex items-start" aria-label="Progress">
      {steps.map((s, i) => {
        const done = i < at
        const now = i === at
        const warn = now && s === "parts"
        return (
          <li key={s} className="relative flex flex-1 flex-col items-center gap-1.5 text-center" aria-current={now ? "step" : undefined}>
            {i > 0 && (
              <span aria-hidden="true" className={cn("absolute top-3 right-1/2 h-0.5 w-full -translate-y-1/2", done || now ? "bg-brand" : "bg-surface-3")} />
            )}
            <span
              className={cn(
                "relative grid size-6 place-items-center rounded-full border-2 text-[0.625rem] font-semibold",
                done && "border-brand bg-brand text-primary-foreground",
                now && !warn && "border-brand bg-surface text-brand-ink",
                warn && "border-warn bg-surface text-warn",
                !done && !now && "border-surface-3 bg-surface text-fg-4"
              )}
            >
              {now && <span aria-hidden="true" className={cn("absolute -inset-1 rounded-full motion-safe:animate-ping", warn ? "bg-warn/25" : "bg-brand/25")} />}
              {done ? <CheckIcon weight="bold" className="size-3" /> : i + 1}
            </span>
            <span className={cn("text-2xs leading-tight", now ? "font-semibold text-foreground" : "text-fg-3")}>{t(`cust.steps.${s}` as Key)}</span>
          </li>
        )
      })}
    </ol>
  )
}

function Message({ msg, t, at, onReply, busy }: { msg: StatusMessage; t: T; at: (m: number) => string; onReply: (i: number) => void; busy: boolean }) {
  const waiting = msg.status === "delivered" && msg.options.length > 0
  return (
    <li className="space-y-2">
      <div className="flex items-end gap-2">
        <span aria-hidden="true" className="grid size-7 shrink-0 place-items-center rounded-full bg-brand-soft">
          <LogoMark className="size-4" />
        </span>
        <div className="max-w-[86%] rounded-2xl rounded-bl-sm border border-border bg-surface px-3.5 py-2.5 text-sm leading-relaxed text-foreground shadow-[0_6px_20px_-12px_rgb(0_0_0/0.5)]">
          {msg.body}
          {msg.sent_at != null && <span className="mt-1 block text-2xs text-fg-3">{at(msg.sent_at)}</span>}
        </div>
      </div>
      {waiting ? (
        <div className="space-y-1.5" role="group" aria-label={t("cust.choose")}>
          <p className="text-2xs font-medium tracking-wide text-fg-3 uppercase">{t("cust.choose")}</p>
          <div className="grid gap-2">
            {msg.options.map((o, i) => (
              <Button
                key={o}
                variant={i === 0 ? "default" : "outline"}
                className={cn("h-12 justify-start rounded-xl text-base", i === 0 && "shadow-[0_10px_30px_-12px_var(--brand)]")}
                disabled={busy}
                onClick={() => onReply(i)}
              >
                {o}
              </Button>
            ))}
          </div>
        </div>
      ) : msg.reply ? (
        <div className="flex justify-end">
          <span className="flex items-center gap-1 rounded-2xl rounded-tr-sm bg-primary px-3.5 py-2 text-sm text-primary-foreground">
            <CheckIcon weight="bold" className="size-3.5" /> {msg.reply}
          </span>
        </div>
      ) : null}
    </li>
  )
}

function LangMenu() {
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

/** What the customer sees from the text link: their car, honest timing, and answers in one tap. */
export function StatusPage() {
  const qc = useQueryClient()
  const sid = useSession((s) => s.sessionId)
  const refresh = useCallback(() => void qc.invalidateQueries({ queryKey: statusKey(sid) }), [qc, sid])
  useLiveConnection(refresh)
  const { data: s, isLoading, isError, error, refetch } = useStatus()
  const { t, lang } = useT((s?.language as Lang | undefined) ?? "en")
  const at = (m: number) => fmtClockIn(m, lang)
  const [answered, setAnswered] = useState<string | null>(null)
  const reply = useMutation({
    mutationFn: ({ id, option }: { id: string; option: number }) => api.post<unknown>(`/api/messages/${id}/reply`, { option }),
    onSuccess: (_d, v) => {
      setAnswered(v.id)
      toast.success(t("cust.sent"))
    },
    onError: (e) => toast.error(e instanceof ApiError ? e.detail : String(e)),
    onSettled: refresh,
  })

  if (isError) {
    return (
      <div className="mx-auto max-w-md p-4">
        <QueryError what="your repair status" error={error} onRetry={() => void refetch()} />
      </div>
    )
  }
  if (isLoading || !s) {
    return (
      <div className="mx-auto max-w-md space-y-3 p-4">
        <Skeleton className="h-40 rounded-xl" />
        <Skeleton className="h-64 rounded-xl" />
      </div>
    )
  }
  const ready = s.status === "done"
  const when = s.expected_ready != null ? at(s.expected_ready) : null
  const headline = ready
    ? t("cust.ready")
    : s.rescheduled_to != null
      ? t("cust.readyAt", { at: at(s.rescheduled_to) })
      : s.late && when
        ? t("cust.eta", { at: when })
        : t("cust.onTime", { at: at(s.promise_time) })
  const part = s.reason_part ? `${s.reason_part.charAt(0).toUpperCase()}${s.reason_part.slice(1)}` : null
  const why =
    s.reason === "needs_ok"
      ? t("cust.needsOkWhy")
      : s.reason === "waiting_part" && part
        ? s.reason_eta != null
          ? t("cust.partArrives", { part, at: at(s.reason_eta) })
          : t("cust.partComing", { part })
        : null
  // Waiting on the customer's own OK isn't "waiting on a part": the work is underway.
  const step = s.reason === "needs_ok" && s.step === "parts" ? "working" : s.step

  return (
    <div className="min-h-dvh bg-background">
      <header className="sticky top-0 z-20 border-b border-[var(--glass-line)] bg-surface/75 backdrop-blur-xl">
        <div className="mx-auto flex h-14 max-w-md items-center gap-3 px-4">
          <LogoMark className="size-7" />
          <span className="min-w-0 flex-1 truncate text-sm font-semibold text-foreground">{s.store_name}</span>
          <LangMenu />
          <PhoneSeatMenu lang={s.language as Lang} />
        </div>
      </header>
      <ReconnectBanner />
      <main className="mx-auto max-w-md space-y-5 px-4 pt-5 pb-16">
        <section
          data-tour="status-card"
          className="relative space-y-5 overflow-hidden rounded-2xl border border-border bg-surface p-5 shadow-[0_20px_50px_-24px_rgb(0_0_0/0.6)]"
          aria-label={t("cust.ro", { ro: s.ro_number })}
        >
          <span
            aria-hidden="true"
            className="pointer-events-none absolute inset-x-0 top-0 h-36 bg-[radial-gradient(120%_100%_at_100%_0%,color-mix(in_oklab,var(--brand)_18%,transparent),transparent_70%)]"
          />
          <div className="relative">
            <p className="text-sm text-fg-2">{t("cust.hello", { name: s.first_name })}</p>
            <h1 className="mt-0.5 flex items-center gap-2 text-lg font-semibold text-foreground">
              <span aria-hidden="true" className="grid size-8 place-items-center rounded-lg bg-brand-soft text-brand-ink">
                <CarIcon weight="duotone" className="size-5" />
              </span>
              {t("cust.vehicle", { vehicle: s.vehicle })}
            </h1>
            <p className="font-mono text-2xs text-fg-3 tabular">{t("cust.ro", { ro: s.ro_number })}</p>
          </div>
          <div>
            <p className={cn("relative text-3xl leading-tight font-semibold tracking-[-0.03em]", ready ? "text-ok" : s.late ? "text-warn" : "text-foreground")} aria-live="polite">
              {headline}
            </p>
            {!ready && s.late && <p className="text-sm text-fg-3">{t("cust.promised", { at: at(s.promise_time) })}</p>}
          </div>
          <Progress step={step} t={t} showParts={step === "parts" || s.reason === "waiting_part"} />
          {s.loaner && <p className="rounded-md bg-info-soft px-3 py-2 text-sm text-foreground">{t("cust.loanerReady")}</p>}
          {s.rescheduled_to != null && <p className="rounded-md bg-info-soft px-3 py-2 text-sm text-foreground">{t("cust.rescheduled", { at: at(s.rescheduled_to) })}</p>}
          {why && (
            <div className={cn("rounded-md px-3 py-2", s.reason === "needs_ok" ? "bg-warn-soft" : "bg-surface-2")}>
              <p className="text-2xs font-medium tracking-wide text-fg-3 uppercase">{t("cust.why")}</p>
              <p className="text-sm text-foreground">{why}</p>
            </div>
          )}
        </section>

        <section data-tour="status-messages" aria-label={t("cust.messages")}>
          <h2 className="mb-2 flex items-center gap-1.5 text-2xs font-medium tracking-wide text-fg-3 uppercase">
            <ChatCircleTextIcon className="size-4" /> {t("cust.messages")}
          </h2>
          {s.messages.length === 0 ? (
            <p className="text-sm text-fg-3">{t("cust.none")}</p>
          ) : (
            <ol className="space-y-4">
              {s.messages.map((m) => (
                <Message
                  key={m.id}
                  msg={m}
                  t={t}
                  at={at}
                  busy={reply.isPending || answered === m.id}
                  onReply={(option) => reply.mutate({ id: m.id, option })}
                />
              ))}
            </ol>
          )}
        </section>

        <section aria-label={t("cust.work")}>
          <h2 className="mb-2 flex items-center gap-1.5 text-2xs font-medium tracking-wide text-fg-3 uppercase">
            <WrenchIcon className="size-4" /> {t("cust.work")}
          </h2>
          <ul className="divide-y divide-border rounded-xl border border-border bg-surface">
            {s.lines.map((l) => (
              <li key={l.id} className="flex items-center justify-between gap-3 px-4 py-3 text-sm">
                <span className="text-foreground">{l.description}</span>
                <span
                  className={cn(
                    "shrink-0 text-xs",
                    l.state === "needs_ok" ? "font-medium text-warn" : l.state === "declined" ? "text-fg-3 line-through" : l.state === "done" ? "text-ok" : "text-fg-3"
                  )}
                >
                  {l.state === "needs_ok"
                    ? t("cust.needsYou")
                    : l.state === "declined"
                      ? t("cust.declined")
                      : l.state === "done"
                        ? t("status.done")
                        : l.state === "waiting_part"
                          ? t("cust.steps.parts")
                          : l.state === "in_progress"
                            ? t("status.in_progress")
                            : t("status.scheduled")}
                </span>
              </li>
            ))}
          </ul>
        </section>

        {s.store_phone && (
          <a href={`tel:${s.store_phone}`} className="flex items-center justify-center gap-1.5 text-sm text-fg-2 hover:text-foreground">
            <PhoneIcon className="size-4" /> {t("cust.call", { phone: s.store_phone })}
          </a>
        )}
      </main>
    </div>
  )
}
