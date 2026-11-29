import { ArrowRightIcon, CalendarCheckIcon, CarIcon, CarProfileIcon, CheckIcon, PlusCircleIcon } from "@phosphor-icons/react"
import { useState } from "react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { ActionCard } from "@/features/governance/ActionCard"
import { api, ApiError } from "@/lib/api/client"
import { OptionPicker, QuoteSummary } from "@/features/intake/QuoteView"
import type { AgentCard, BookingCardT, ConfirmLineCardT, LotUpdateCardT, PlanCardT } from "@/lib/api/types"
import { useLotUpdate } from "@/lib/lot"
import { useBookVisit } from "@/lib/intake"
import { fmtClock } from "@/lib/time"
import { useActions, useCanDecide } from "@/lib/governance"
import { useSession } from "@/lib/session"
import { useVoice } from "@/lib/voice"

function PlanCardView({ card, onOpen }: { card: PlanCardT; onOpen: (id: string) => void }) {
  const voice = useVoice((s) => s.decided[card.plan_id])
  return (
    <div className="rounded-lg border border-border bg-surface px-3.5 py-3">
      <div className="flex items-center gap-2 text-2xs font-medium tracking-wide text-fg-3 uppercase">
        <CalendarCheckIcon className="size-3.5" /> Proposed plan · {card.changes} change{card.changes === 1 ? "" : "s"}
      </div>
      <p className="mt-1 text-sm text-foreground">{card.headline}</p>
      {voice?.outcome === "done" ? (
        <p className="mt-2 flex items-center gap-1 text-xs text-ok">
          <CheckIcon /> Applied by voice. You can undo it from the inbox.
        </p>
      ) : (
        <Button size="sm" variant="outline" className="mt-2.5" onClick={() => onOpen(card.plan_id)}>
          Review it on the board <ArrowRightIcon />
        </Button>
      )}
    </div>
  )
}

function ConfirmLineView({ card }: { card: ConfirmLineCardT }) {
  const persona = useSession((s) => s.persona)
  const [clicked, setState] = useState<"idle" | "busy" | "added">("idle")
  const byVoice = useVoice((s) => s.decided[`${card.ro_id}:${card.op_code}`]?.outcome === "done")
  const state = byVoice ? "added" : clicked
  const add = async () => {
    if (!persona) return
    setState("busy")
    try {
      await api.post("/api/events", {
        type: "RO_LINE_ADDED",
        store_id: persona.store_id,
        payload: { ro_id: card.ro_id, op: card.op_code, note: card.note, found_by: persona.technician_id ?? undefined },
      })
      setState("added")
      toast.success(`Added to RO ${card.ro_number}`, { description: card.description })
    } catch (e) {
      setState("idle")
      toast.error("Couldn't add it", { description: e instanceof ApiError ? e.detail : undefined })
    }
  }
  return (
    <div className="rounded-lg border border-warn/40 bg-surface px-3.5 py-3">
      <div className="flex items-center gap-2 text-2xs font-medium tracking-wide text-fg-3 uppercase">
        <PlusCircleIcon className="size-3.5" /> Add work to RO {card.ro_number}
      </div>
      <p className="mt-1 text-sm font-medium text-foreground">{card.description}</p>
      {card.parts.length > 0 && (
        <ul className="mt-1 space-y-0.5 text-xs text-fg-3">
          {card.parts.map((p) => (
            <li key={p} className="font-mono">
              {p}
            </li>
          ))}
        </ul>
      )}
      <div className="mt-2.5 flex items-center gap-2">
        {state === "added" ? (
          <span className="flex items-center gap-1 text-xs text-ok">
            <CheckIcon /> Added. PartsPilot is checking parts and the customer's OK.
          </span>
        ) : (
          <>
            <Button size="sm" data-primary-action disabled={state === "busy"} onClick={add}>
              Add to RO {card.ro_number}
            </Button>
            <span className="text-2xs text-fg-3">Nothing changes until you confirm.</span>
          </>
        )}
      </div>
    </div>
  )
}

function BookingView({ card }: { card: BookingCardT }) {
  const q = card.quote
  const book = useBookVisit(q.store_id)
  const [option, setOption] = useState<string | null>(card.option_id || q.options[0]?.id || null)
  const [booked, setBooked] = useState<string | null>(null)
  const byVoice = useVoice((s) => s.decided[`${q.id}:${card.option_id}`])
  const done = booked ?? (byVoice?.outcome === "done" ? byVoice.message : null)
  const chosen = q.options.find((o) => o.id === option)
  const submit = () => {
    if (!option) return
    book.mutate(
      { quote_id: q.id, option_id: option as "soonest" | "least", customer: "Walk-in", lang: "en" },
      {
        onSuccess: (b) => {
          setBooked([b.summary, b.dispatcher].filter(Boolean).join(" "))
          toast.success(`RO ${b.ro_number} booked`, { description: b.summary })
        },
        onError: (e) => toast.error("Couldn't book it", { description: e instanceof ApiError ? e.detail : undefined }),
      }
    )
  }
  return (
    <div className="space-y-2.5 rounded-lg border border-warn/40 bg-surface px-3.5 py-3">
      <div className="flex items-center gap-2 text-2xs font-medium tracking-wide text-fg-3 uppercase">
        <CarProfileIcon className="size-3.5" /> Visit quote · {q.vehicle_label} · {q.request.waiter ? "waiting" : "drop-off"}
      </div>
      <QuoteSummary quote={q} compact />
      {done ? (
        <p className="flex items-start gap-1 text-xs text-ok">
          <CheckIcon className="mt-px shrink-0" /> {done}
        </p>
      ) : q.options.length > 0 ? (
        <>
          <OptionPicker options={q.options} value={option} onChange={setOption} disabled={book.isPending} />
          <div className="flex items-center gap-2">
            <Button size="sm" data-primary-action disabled={!chosen || book.isPending} onClick={submit}>
              {book.isPending ? "Booking…" : chosen ? `Book for ${fmtClock(chosen.start)}` : "Pick a slot"}
            </Button>
            <span className="text-2xs text-fg-3">Nothing is booked until you confirm.</span>
          </div>
        </>
      ) : null}
    </div>
  )
}

function LotUpdateView({ card }: { card: LotUpdateCardT }) {
  const log = useLotUpdate(card.store_id)
  const [done, setDone] = useState<string | null>(null)
  const byVoice = useVoice((s) => s.decided[card.stock_no])
  const result = done ?? (byVoice?.outcome === "done" ? byVoice.message : null)
  const submit = () =>
    log.mutate(card.update, {
      onSuccess: (out) => {
        setDone([out.summary, ...out.parts].join(" "))
        toast.success(`Logged ${card.stock_no}`, { description: out.summary })
      },
      onError: (e) => toast.error("Couldn't log it", { description: e instanceof ApiError ? e.detail : undefined }),
    })
  return (
    <div className="rounded-lg border border-warn/40 bg-surface px-3.5 py-3">
      <div className="flex items-center gap-2 text-2xs font-medium tracking-wide text-fg-3 uppercase">
        <CarIcon className="size-3.5" /> Lot update · {card.stock_no}
      </div>
      <p className="mt-1 text-xs text-fg-2">{card.label}</p>
      <ul className="mt-1.5 space-y-0.5 text-sm text-foreground">
        {card.work.map((w) => (
          <li key={w}>+ {w}</li>
        ))}
        {card.cosmetic.map((c) => (
          <li key={c} className="text-fg-2">
            Body shop: {c}
          </li>
        ))}
        {card.move && <li className="font-mono text-xs text-fg-2">{card.move}</li>}
        {!card.work.length && !card.cosmetic.length && !card.move && <li className="text-fg-2">Seen here</li>}
      </ul>
      <div className="mt-2.5 flex items-center gap-2">
        {result ? (
          <span className="flex items-start gap-1 text-xs text-ok">
            <CheckIcon className="mt-px shrink-0" /> {result}
          </span>
        ) : (
          <>
            <Button size="sm" data-primary-action disabled={log.isPending} onClick={submit}>
              {log.isPending ? "Logging…" : `Log ${card.stock_no}`}
            </Button>
            <span className="text-2xs text-fg-3">Nothing changes until you confirm.</span>
          </>
        )}
      </div>
    </div>
  )
}

function LiveActionCard({ card }: { card: Extract<AgentCard, { kind: "action" }> }) {
  const { data: actions } = useActions(card.action.store_id)
  const canDecide = useCanDecide()
  const live = actions?.find((a) => a.id === card.action.id) ?? card.action
  if (live.status !== "pending_approval") {
    return (
      <div className="rounded-lg border border-border bg-surface px-3.5 py-2.5 text-xs text-fg-2">
        <span className="font-medium text-foreground">{live.summary}</span>
        <span className="block text-fg-3">{live.status === "executed" ? live.result || "Done." : live.result || live.status.replace("_", " ")}</span>
      </div>
    )
  }
  return <ActionCard action={live} canDecide={canDecide(live)} />
}

export function AgentCardView({ card, onOpenPlan }: { card: AgentCard; onOpenPlan: (id: string) => void }) {
  switch (card.kind) {
    case "action":
      return <LiveActionCard card={card} />
    case "plan":
      return <PlanCardView card={card} onOpen={onOpenPlan} />
    case "confirm_line":
      return <ConfirmLineView card={card} />
    case "booking":
      return <BookingView card={card} />
    case "lot":
      return <LotUpdateView card={card} />
    case "navigate":
      return (
        <div className="flex items-center gap-1.5 text-2xs text-fg-3">
          <ArrowRightIcon className="size-3" /> Opened {card.label}
        </div>
      )
  }
}
