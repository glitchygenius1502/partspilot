import {
  ArrowClockwiseIcon,
  ArrowUpIcon,
  CheckCircleIcon,
  CircleNotchIcon,
  ListMagnifyingGlassIcon,
  StopIcon,
  WarningCircleIcon,
  XIcon,
} from "@phosphor-icons/react"
import { AnimatePresence, motion } from "motion/react"
import { useEffect, useRef, useState } from "react"
import { useLocation, useNavigate } from "react-router"

import { AiMark } from "@/components/brand/AiMark"
import { Button } from "@/components/ui/button"
import { ask, resetConversation, stop, useAgent, useAgentStatus, useBriefing, useTranscript, type ChatTurn, type Screen } from "@/lib/agent"
import type { AgentCard } from "@/lib/api/types"
import { useLive } from "@/lib/live"
import { useSession } from "@/lib/session"
import { fmtClock } from "@/lib/time"
import { useUi } from "@/lib/ui"
import { cn, isTypingTarget } from "@/lib/utils"
import { configureVoice, endVoice, notifyView, pressEnd, pressStart, sendVoiceText, useVoice, voiceConnected } from "@/lib/voice"

import { AgentCardView } from "./AgentCards"
import { RichText } from "./RichText"
import { MicButton, SpokenMark, VoiceBar } from "./Voice"

function screenOf(path: string, search: string): Screen {
  if (path.includes("control-tower")) return search.includes("ro=") ? "repair_order" : "control_tower"
  if (path.includes("parts-desk")) return "parts_desk"
  if (path.includes("impact")) return "impact"
  if (path.includes("policies")) return "policies"
  if (path.includes("audit")) return "audit"
  if (path.startsWith("/tech")) return "tech"
  return "other"
}

function Trace({ turn }: { turn: ChatTurn }) {
  return (
    <div className="mt-2 rounded-md border border-border bg-background px-3 py-2 text-2xs">
      <div className="mb-1.5 flex items-center justify-between text-fg-3">
        <span className="font-medium tracking-wide uppercase">Trace</span>
        <span className="font-mono tabular">
          {turn.offline ? "offline engine" : (turn.model ?? "PartsPilot")} · {(turn.ms / 1000).toFixed(1)} s
          {turn.via === "voice" ? " to first word" : ""}
        </span>
      </div>
      {turn.tools.length === 0 && <p className="text-fg-3">No tools were needed.</p>}
      <ol className="space-y-2">
        {turn.tools.map((t, i) => (
          <li key={t.id}>
            <div className="flex items-center gap-1.5">
              <span className="font-mono text-fg-3 tabular">{i + 1}.</span>
              <span className="font-mono font-medium text-foreground">{t.name}</span>
              {t.trace && <span className="ml-auto font-mono text-fg-3 tabular">{t.trace.ms} ms</span>}
            </div>
            {t.trace && (
              <>
                <pre className="mt-0.5 overflow-x-auto rounded-xs bg-surface-2 px-1.5 py-1 font-mono whitespace-pre-wrap text-fg-2">
                  {JSON.stringify(t.trace.args)}
                </pre>
                <div className={cn("mt-0.5", t.trace.ok ? "text-fg-2" : "text-danger")}>→ {t.trace.summary}</div>
              </>
            )}
          </li>
        ))}
      </ol>
      {turn.notice && <p className="mt-2 text-fg-3">{turn.notice}</p>}
    </div>
  )
}

function Turn({ turn, onOpenPlan }: { turn: ChatTurn; onOpenPlan: (id: string) => void }) {
  const [traceOpen, setTraceOpen] = useState(false)
  const working = turn.status === "streaming"
  return (
    <li className="space-y-2">
      <div className="flex justify-end">
        <div className="max-w-[85%] rounded-2xl rounded-br-sm bg-surface-3 px-3 py-2 text-sm text-foreground">
          {turn.via === "voice" && <SpokenMark />}
          {turn.user || (working ? <span className="text-fg-3">…</span> : <span className="text-fg-3">(spoken)</span>)}
        </div>
      </div>
      <div className="flex gap-2.5">
        <AiMark active={working} className="mt-1 size-4" />
        <div className="min-w-0 flex-1 space-y-2">
          {turn.tools.length > 0 && (
            <ul className="flex flex-wrap gap-1.5" aria-label="What PartsPilot checked">
              {turn.tools.map((t) => (
                <li
                  key={t.id}
                  className={cn(
                    "flex items-center gap-1 rounded-full border px-2 py-0.5 text-2xs",
                    t.trace && !t.trace.ok ? "border-danger/40 text-danger" : "border-border text-fg-2"
                  )}
                >
                  {t.trace ? (
                    t.trace.ok ? <CheckCircleIcon className="size-3 text-ok" /> : <WarningCircleIcon className="size-3" />
                  ) : (
                    <CircleNotchIcon className="size-3 animate-spin" />
                  )}
                  {t.trace?.summary && t.trace.ok ? t.trace.summary : t.label}
                </li>
              ))}
            </ul>
          )}
          {turn.reply ? (
            <div className="text-sm leading-relaxed text-fg-2" aria-live={working ? "polite" : undefined}>
              <RichText text={turn.reply} />
            </div>
          ) : working ? (
            <p className="text-sm text-fg-3">Thinking…</p>
          ) : null}
          {turn.cards.map((c, i) => (
            <AgentCardView key={i} card={c} onOpenPlan={onOpenPlan} />
          ))}
          {turn.status === "error" && <p className="text-xs text-danger">{turn.notice}</p>}
          {turn.status === "done" && (
            <div className="flex items-center gap-2 text-2xs text-fg-4">
              <span>
                {turn.offline ? "Offline mode" : (turn.model ?? "PartsPilot")}
                {turn.via === "voice" && !turn.offline && turn.model?.includes("live") && turn.ms > 0 && ` · first word in ${(turn.ms / 1000).toFixed(1)} s`}
              </span>
              <span>·</span>
              <button type="button" className="hover:text-fg-2" onClick={() => setTraceOpen((v) => !v)} aria-expanded={traceOpen}>
                {traceOpen ? "Hide trace" : "Show trace"}
              </button>
              {turn.offline && turn.notice && <span className="truncate" title={turn.notice}>· {turn.notice}</span>}
            </div>
          )}
          {traceOpen && <Trace turn={turn} />}
        </div>
      </div>
    </li>
  )
}

function Briefing({ onAsk }: { onAsk: (text: string) => void }) {
  const clock = useLive((s) => s.clock)
  const kind = clock >= 16 * 60 ? "end_of_day" : "morning"
  const { data } = useBriefing(kind, true)
  const navigate = useNavigate()
  if (!data) return null
  return (
    <section className="rounded-lg border border-border bg-surface px-4 py-3.5" aria-label={data.title}>
      <div className="flex items-baseline justify-between">
        <h3 className="text-sm font-semibold text-foreground">{data.title}</h3>
        <span className="font-mono text-2xs text-fg-3 tabular">{fmtClock(data.at)}</span>
      </div>
      <p className="mt-1 text-sm text-fg-2">{data.headline}</p>
      <ul className="mt-2.5 space-y-1.5">
        {data.items.map((item, i) => (
          <li key={i} className="flex gap-2 text-xs text-fg-2">
            <span
              className={cn(
                "mt-1.5 size-1.5 shrink-0 rounded-full",
                item.tone === "danger" ? "bg-danger" : item.tone === "warn" ? "bg-warn" : item.tone === "ok" ? "bg-ok" : "bg-info"
              )}
              aria-hidden="true"
            />
            {item.ro_id ? (
              <button type="button" className="text-left hover:text-foreground hover:underline" onClick={() => navigate(`/app/control-tower?ro=${item.ro_id}`)}>
                {item.text}
              </button>
            ) : (
              <span>{item.text}</span>
            )}
          </li>
        ))}
      </ul>
      <button type="button" className="mt-3 text-xs text-brand-ink hover:underline" onClick={() => onAsk(kind === "morning" ? "What should I do first?" : "How did today go?")}>
        {kind === "morning" ? "What should I do first?" : "How did today go?"}
      </button>
    </section>
  )
}

/** Ask PartsPilot: a side panel that streams answers, shows what it checked, and puts actions on cards. */
export function AgentDock() {
  const open = useAgent((s) => s.open)
  const turns = useAgent((s) => s.turns)
  const busy = useAgent((s) => s.busy)
  const setOpen = useAgent((s) => s.setOpen)
  const hydrate = useAgent((s) => s.hydrate)
  const openPlan = useAgent((s) => s.openPlan)
  const { data: status } = useAgentStatus(open)
  const { data: transcript } = useTranscript(open)
  const [text, setText] = useState("")
  const navigate = useNavigate()
  const location = useLocation()
  const setViewStore = useUi((s) => s.setViewStore)
  const scroller = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  const offline = !!status && (!status.llm_enabled || status.healthy_models.length === 0)
  const voicePhase = useVoice((s) => s.phase)
  const voiceEngine = useVoice((s) => s.engine)
  const token = useSession((s) => s.token)
  const screen = screenOf(location.pathname, location.search)

  useEffect(() => {
    if (transcript) hydrate(transcript)
  }, [transcript, hydrate])
  // Voice follows the dock: the mic is released when it closes or the seat changes.
  useEffect(() => {
    if (!open) endVoice()
  }, [open])
  useEffect(() => () => endVoice(), [token])
  useEffect(() => notifyView(screen), [screen])
  useEffect(() => {
    if (!open) return
    // Hold Space to talk (anywhere but a text field or a control that Space already presses).
    const typingOrControl = (e: KeyboardEvent) =>
      isTypingTarget(e) || !!(e.target as HTMLElement | null)?.closest("button,a,[role='button'],[role='radio'],[role='tab']")
    const down = (e: KeyboardEvent) => {
      if (e.code !== "Space" || e.repeat || e.metaKey || e.ctrlKey || e.altKey || typingOrControl(e)) return
      e.preventDefault()
      void pressStart()
    }
    const up = (e: KeyboardEvent) => {
      if (e.code !== "Space" || !useVoice.getState().holding) return
      e.preventDefault()
      pressEnd()
    }
    window.addEventListener("keydown", down)
    window.addEventListener("keyup", up)
    return () => {
      window.removeEventListener("keydown", down)
      window.removeEventListener("keyup", up)
    }
  }, [open])
  useEffect(() => {
    scroller.current?.scrollTo({ top: scroller.current.scrollHeight, behavior: "smooth" })
  }, [turns])
  useEffect(() => {
    if (open) window.setTimeout(() => input.current?.focus(), 60)
  }, [open])
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "j") {
        e.preventDefault()
        useAgent.getState().toggle()
      } else if (e.key === "Escape" && useAgent.getState().open && !isTypingTarget(e)) {
        setOpen(false)
      }
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [setOpen])

  const onCard = (card: AgentCard) => {
    if (card.kind === "navigate" && card.to.startsWith("/app/")) {
      if (card.store_id) setViewStore(card.store_id)
      navigate(card.to)
    }
    if (card.kind === "plan") {
      openPlan(card.plan_id)
      if (!location.pathname.includes("control-tower")) navigate("/app/control-tower")
    }
  }
  useEffect(() => {
    configureVoice({ onCard, view: () => screen, live: status?.voice_live ?? true })
  })
  const send = (q: string) => {
    const question = q.trim()
    if (!question || busy) return
    setText("")
    if (voiceConnected() && sendVoiceText(question)) return // keep talking in the same voice session
    void ask(question, screen, onCard)
  }
  const onOpenPlan = (id: string) => {
    openPlan(id)
    navigate("/app/control-tower")
  }

  return (
    <AnimatePresence>
      {open && (
        <motion.aside
          key="dock"
          role="complementary"
          aria-label="Ask PartsPilot"
          initial={{ x: 24, opacity: 0 }}
          animate={{ x: 0, opacity: 1 }}
          exit={{ x: 24, opacity: 0 }}
          transition={{ duration: 0.18 }}
          className="fixed top-12 right-0 bottom-0 z-40 flex w-[440px] max-w-full flex-col border-l border-border bg-surface shadow-2xl xl:top-0 xl:shadow-none"
        >
          <header className="flex h-12 shrink-0 items-center gap-2 border-b border-border px-4">
            <AiMark className="size-4" />
            <span className="text-sm font-semibold text-foreground">PartsPilot</span>
            <span
              className={cn(
                "rounded-sm px-1.5 py-0.5 text-2xs",
                voiceEngine === "live" && voicePhase !== "off" ? "ring-ai text-foreground" : offline ? "bg-warn-soft text-warn" : "bg-surface-2 text-fg-3"
              )}
            >
              {voiceEngine === "live" && voicePhase !== "off" ? "Gemini Live" : offline ? "Offline mode" : status ? "Gemini" : "…"}
            </span>
            <div className="ml-auto flex items-center gap-0.5">
              <Button size="icon-sm" variant="ghost" aria-label="New conversation" disabled={busy} onClick={() => void resetConversation()}>
                <ArrowClockwiseIcon />
              </Button>
              <Button size="icon-sm" variant="ghost" aria-label="Close PartsPilot" onClick={() => setOpen(false)}>
                <XIcon />
              </Button>
            </div>
          </header>
          <div ref={scroller} className="min-h-0 flex-1 space-y-4 overflow-auto px-4 py-4" data-focus-scope>
            {turns.length === 0 && (
              <>
                <Briefing onAsk={send} />
                <div>
                  <div className="mb-1.5 flex items-center gap-1.5 text-2xs font-medium tracking-wide text-fg-3 uppercase">
                    <ListMagnifyingGlassIcon className="size-3.5" /> Try asking
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {(status?.suggestions ?? []).map((s) => (
                      <button
                        key={s}
                        type="button"
                        onClick={() => send(s)}
                        className="rounded-full border border-border-strong px-2.5 py-1 text-xs text-fg-2 transition-colors hover:border-brand/60 hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
                      >
                        {s}
                      </button>
                    ))}
                  </div>
                  <p className="mt-3 text-2xs leading-relaxed text-fg-4">
                    PartsPilot reads the shop through its tools and answers in English, Spanish or Hindi. It can prepare transfers,
                    orders, texts and plans, but nothing happens until you confirm. Customer names and numbers are never sent to
                    the model.
                  </p>
                </div>
              </>
            )}
            <ol className="space-y-5">
              {turns.map((t) => (
                <Turn key={t.id} turn={t} onOpenPlan={onOpenPlan} />
              ))}
            </ol>
          </div>
          <VoiceBar />
          <form
            className="shrink-0 border-t border-border p-3"
            onSubmit={(e) => {
              e.preventDefault()
              send(text)
            }}
          >
            <div className="flex items-end gap-2 rounded-lg border border-border bg-background px-3 py-2 focus-within:ring-2 focus-within:ring-ring">
              <textarea
                ref={input}
                value={text}
                onChange={(e) => setText(e.target.value.slice(0, 500))}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault()
                    send(text)
                  }
                }}
                rows={Math.min(4, Math.max(1, text.split("\n").length))}
                placeholder={voicePhase !== "off" ? "Or type here…" : "Ask about parts, jobs or the day…"}
                aria-label="Ask PartsPilot"
                className="max-h-28 min-w-0 flex-1 resize-none bg-transparent text-sm outline-none placeholder:text-fg-4"
              />
              <MicButton disabled={busy} />
              {busy ? (
                <Button size="icon-sm" type="button" variant="outline" aria-label="Stop" onClick={stop}>
                  <StopIcon weight="fill" />
                </Button>
              ) : (
                <Button size="icon-sm" type="submit" aria-label="Send" disabled={!text.trim()}>
                  <ArrowUpIcon weight="bold" />
                </Button>
              )}
            </div>
            <div className="mt-1.5 flex justify-between text-2xs text-fg-4">
              <span>Enter to send · hold Space or the mic to talk</span>
              <span>⌘J</span>
            </div>
          </form>
        </motion.aside>
      )}
    </AnimatePresence>
  )
}
