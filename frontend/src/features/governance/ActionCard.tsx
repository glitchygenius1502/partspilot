import { ArrowCounterClockwiseIcon, ChatCircleTextIcon, CheckIcon, PencilSimpleIcon, ShieldCheckIcon, UserCheckIcon, XIcon } from "@phosphor-icons/react"
import { useEffect, useRef, useState } from "react"
import { toast } from "sonner"

import { AiAttribution } from "@/components/brand/AiMark"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { ApiError } from "@/lib/api/client"
import type { Action } from "@/lib/api/types"
import { refocusWithin, useDrafts } from "@/lib/drafts"
import { useDecideAction, useUndoAction } from "@/lib/governance"
import { linkProps } from "@/lib/linked"
import { useOneAtATime, whenDone } from "@/lib/mutation"
import { fmtClock, inr } from "@/lib/time"
import { cn } from "@/lib/utils"

import { ACTION_STATUS, ACTION_TYPE, LANG_NAME, STATUS_BADGE } from "./labels"

const DONE_LABEL: Record<Action["type"], string> = {
  transfer_request: "Request sent",
  vendor_po: "Order placed",
  schedule_commit: "Plan applied",
  customer_msg: "Text sent",
  verify_pick: "Count task sent",
}

const APPROVE_LABEL: Record<Action["type"], string> = {
  transfer_request: "Approve request",
  vendor_po: "Place order",
  schedule_commit: "Apply plan",
  customer_msg: "Send text",
  verify_pick: "Send count task",
}

function errorText(e: unknown) {
  return e instanceof ApiError ? e.detail : undefined
}

/** A customer text exactly as it will arrive, in a phone-style bubble. */
export function TextBubble({ body, lang, className }: { body: string; lang?: string | null; className?: string }) {
  return (
    <div className={cn("relative rounded-2xl rounded-br-sm bg-brand-soft px-3 py-2 text-[0.8125rem] leading-snug text-foreground", className)}>
      {body}
      {lang && lang !== "en" && <span className="ml-1.5 align-middle text-2xs text-fg-3">· {LANG_NAME[lang] ?? lang}</span>}
    </div>
  )
}

export function ActionCard({ action, canDecide, onFocusRo }: { action: Action; canDecide: boolean; onFocusRo?: (roId: string) => void }) {
  const decide = useDecideAction()
  const once = useOneAtATime()
  const [editing, setEditing] = useState(false)
  const body = useDrafts((s) => s.bodies[action.id]) ?? action.preview
  const setBody = (v: string) => useDrafts.getState().setBody(action.id, v)
  const [rejecting, setRejecting] = useState(false)
  const [note, setNote] = useState("")
  const card = useRef<HTMLElement>(null)
  const rejectButton = useRef<HTMLButtonElement>(null)
  const wasRejecting = useRef(false)
  useEffect(() => {
    if (wasRejecting.current && !rejecting) rejectButton.current?.focus() // cancel returns focus
    wasRejecting.current = rejecting
  }, [rejecting])
  const meta = ACTION_TYPE[action.type]
  const Icon = meta.icon
  const isText = action.type === "customer_msg"
  // An aftermarket part needs the customer's yes before it's ordered: the approval records it.
  const payload = (action.executes as { payload?: { needs_consent?: boolean } } | undefined)?.payload
  const needsConsent = payload?.needs_consent === true

  const run = (decision: "approve" | "reject") => {
    const el = card.current
    const scope = el?.closest("[data-focus-scope]")
    // A live update usually removes this card before its own request returns: say what happened anyway.
    once(
      () => decide.mutateAsync({ action, decision, note: decision === "reject" ? note : undefined, body: isText && body !== action.preview ? body : undefined }),
      (a) => {
        useDrafts.getState().clear(action.id)
        refocusWithin(scope, el)
        if (decision === "approve")
          toast.success(a.status === "executed" ? DONE_LABEL[a.type] : ACTION_STATUS[a.status].label, { description: a.result || a.summary })
        else toast("Rejected", { description: "PartsPilot won't suggest this again for this job." })
      },
      (e) => toast.error("Couldn't do that", { description: errorText(e) })
    )
  }

  return (
    <article ref={card} {...linkProps(action.ro_id)} className="rounded-lg border border-warn/40 bg-surface shadow-xs" aria-label={action.summary}>
      <div className="flex items-center gap-2 px-3.5 pt-3 text-2xs text-fg-3">
        <Icon className="size-3.5 text-fg-2" />
        <span className="font-medium tracking-wide uppercase">{meta.label}</span>
        {action.ro_number && action.ro_id && (
          <button
            type="button"
            onClick={() => onFocusRo?.(action.ro_id!)}
            className="rounded-xs font-mono text-fg-2 hover:text-foreground hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
          >
            RO {action.ro_number}
          </button>
        )}
        <span className="ml-auto font-mono tabular">{fmtClock(action.created_at)}</span>
      </div>
      <p className="px-3.5 pt-1.5 text-sm leading-snug font-medium text-foreground">{action.summary}</p>
      {action.rationale && !isText && <p className="line-clamp-2 px-3.5 pt-1 text-xs text-fg-3">{action.rationale}</p>}

      {isText && (
        <div className="px-3.5 pt-2.5">
          {editing ? (
            <Textarea
              value={body}
              onChange={(e) => setBody(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Escape") {
                  e.preventDefault()
                  setEditing(false) // keeps the edit; Preview shows it
                }
              }}
              maxLength={640}
              rows={5}
              className="text-[0.8125rem]"
              aria-label="Message text"
            />
          ) : (
            <TextBubble body={body} lang={action.preview_lang} className="ml-6" />
          )}
          <div className="mt-1 flex items-center justify-between text-2xs text-fg-3">
            <span>{editing ? `${body.length}/640` : "Name and times filled from the RO. No phone number shown."}</span>
            {canDecide && (
              <button type="button" className="flex items-center gap-1 text-fg-2 hover:text-foreground" onClick={() => setEditing((v) => !v)}>
                <PencilSimpleIcon className="size-3" /> {editing ? "Preview" : "Edit"}
              </button>
            )}
          </div>
        </div>
      )}

      {needsConsent && (
        <div className="mx-3.5 mt-2.5 flex items-start gap-1.5 rounded-md bg-warn-soft px-2.5 py-1.5 text-2xs leading-snug text-foreground">
          <UserCheckIcon className="mt-px size-3.5 shrink-0 text-warn" />
          <span>Aftermarket part. Approve once the customer has said yes; it's recorded on the RO.</span>
        </div>
      )}
      <div className="mx-3.5 mt-2.5 flex items-start gap-1.5 rounded-md bg-surface-2 px-2.5 py-1.5 text-2xs leading-snug text-fg-2">
        <ShieldCheckIcon className="mt-px size-3.5 shrink-0 text-fg-3" />
        <span>{action.policy?.reason ?? "Waiting for a decision."}</span>
      </div>
      {(action.cost > 0 || action.distance_km != null) && (
        <div className="flex gap-3 px-3.5 pt-2 font-mono text-2xs text-fg-3 tabular">
          {action.cost > 0 && <span>{inr.format(action.cost)} landed</span>}
          {action.distance_km != null && <span>{action.distance_km.toFixed(0)} km</span>}
          {action.type === "transfer_request" && <span>{action.same_group ? "same group" : "partner network"}</span>}
        </div>
      )}

      {rejecting ? (
        <form
          className="flex items-center gap-2 px-3.5 pt-3 pb-3.5"
          onSubmit={(e) => {
            e.preventDefault()
            run("reject")
          }}
        >
          <Input
            autoFocus
            value={note}
            onChange={(e) => setNote(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Escape") {
                e.preventDefault()
                setRejecting(false)
              }
            }}
            maxLength={280}
            placeholder="Why not? (optional)"
            aria-label="Reason for rejecting (optional)"
            className="h-8 text-xs"
          />
          <Button size="sm" variant="outline" type="submit" disabled={decide.isPending}>
            Reject
          </Button>
          <Button size="icon-sm" variant="ghost" type="button" onClick={() => setRejecting(false)} aria-label="Cancel">
            <XIcon />
          </Button>
        </form>
      ) : (
        <div className="flex items-center gap-2 px-3.5 pt-3 pb-3.5">
          <Button
            size="sm"
            data-primary-action
            disabled={!canDecide || decide.isPending || (isText && !body.trim())}
            onClick={() => run("approve")}
          >
            <CheckIcon /> {needsConsent ? "Customer said yes: order it" : APPROVE_LABEL[action.type]}
          </Button>
          <Button ref={rejectButton} size="sm" variant="ghost" disabled={!canDecide || decide.isPending} onClick={() => setRejecting(true)}>
            Reject
          </Button>
          <AiAttribution className="ml-auto">{action.proposed_by === "PartsPilot" ? "Drafted" : action.proposed_by}</AiAttribution>
        </div>
      )}
    </article>
  )
}

/** A decided action: who decided, what happened, and undo while it's still possible. */
export function ActionRow({ action, canUndo, onFocusRo, compact = false }: { action: Action; canUndo: boolean; onFocusRo?: (roId: string) => void; compact?: boolean }) {
  const undo = useUndoAction()
  const meta = ACTION_TYPE[action.type]
  // A transfer request is "done" once it's sent; what counts is the other store's answer.
  const asked = action.type === "transfer_request" && action.status === "executed"
  const answer = asked ? (/declined/.test(action.result) ? "declined" : /approved/.test(action.result) ? "approved" : "waiting") : null
  const status =
    answer === "declined"
      ? { label: "Declined", tone: "warn" as const }
      : answer === "waiting"
        ? { label: "Sent", tone: "info" as const }
        : ACTION_STATUS[action.status]
  const Icon = meta.icon
  const auto = !!action.decided_by?.endsWith("(auto)")
  const autoLabel = action.decided_by?.startsWith("Dispatcher") ? "dispatcher · auto" : "auto"
  const undoable = action.status === "executed" && action.reversible && !action.undo_note
  const row = useRef<HTMLLIElement>(null)
  return (
    <li ref={row} tabIndex={-1} className={cn("flex gap-2.5 py-2.5 outline-none", !compact && "px-4")}>
      <Icon className="mt-0.5 size-4 shrink-0 text-fg-3" />
      <div className="min-w-0 flex-1">
        <div className="flex items-start gap-2">
          <button
            type="button"
            disabled={!action.ro_id || !onFocusRo}
            onClick={() => action.ro_id && onFocusRo?.(action.ro_id)}
            className="min-w-0 flex-1 text-left text-xs leading-snug text-foreground enabled:hover:underline disabled:cursor-default"
          >
            {action.summary}
          </button>
          <Badge variant={STATUS_BADGE[status.tone]} className="shrink-0">
            {status.label}
          </Badge>
        </div>
        <div className="mt-0.5 flex min-w-0 items-center gap-1.5 text-2xs text-fg-3">
          {auto ? <AiAttribution className="h-4 shrink-0 px-1">{autoLabel}</AiAttribution> : action.decided_by && <span className="shrink-0">{action.decided_by}</span>}
          {action.decided_at != null && <span className="shrink-0 font-mono whitespace-nowrap tabular">{fmtClock(action.decided_at)}</span>}
          {action.result && <span className="min-w-0 truncate">· {action.result}</span>}
        </div>
        {action.customer_reply && (
          <p className="mt-1 inline-flex max-w-full items-center gap-1 rounded-md bg-brand-soft px-1.5 py-0.5 text-2xs font-medium text-brand-ink">
            <ChatCircleTextIcon weight="fill" className="size-3 shrink-0" aria-hidden="true" />
            <span className="truncate">{action.customer_reply}</span>
          </p>
        )}
        {action.undo_note && canUndo && action.status === "executed" && (
          <p className="mt-0.5 text-2xs text-fg-4">{action.undo_note.charAt(0).toUpperCase() + action.undo_note.slice(1)}.</p>
        )}
      </div>
      {undoable && canUndo && (
        <Button
          size="xs"
          variant="ghost"
          className="shrink-0 self-center"
          disabled={undo.isPending}
          aria-label={`Undo: ${action.summary}`}
          onClick={() =>
            whenDone(
              undo.mutateAsync(action),
              () => {
                toast("Undone", { description: action.summary })
                window.setTimeout(() => (row.current?.querySelector<HTMLElement>("button:not([disabled])") ?? row.current)?.focus(), 120)
              },
              (e) => toast.error("Can't undo", { description: errorText(e) })
            )
          }
        >
          <ArrowCounterClockwiseIcon /> Undo
        </Button>
      )}
    </li>
  )
}
