import { ArrowUpIcon, WaveformIcon } from "@phosphor-icons/react"
import { useState } from "react"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { AgentCardView } from "@/features/agent/AgentCards"
import { BigMic } from "@/features/agent/Voice"
import { RichText } from "@/features/agent/RichText"
import { ask, useAgent } from "@/lib/agent"
import type { Key } from "@/lib/i18n"
import { cn } from "@/lib/utils"
import { endVoice, sendVoiceText, useVoice, voiceConnected } from "@/lib/voice"

type T = (key: Key, vars?: Record<string, string | number>) => string

function phaseLabel(phase: string, t: T): string {
  switch (phase) {
    case "listening":
      return t("voice.listening")
    case "thinking":
      return t("voice.thinking")
    case "speaking":
      return t("voice.speaking")
    case "connecting":
      return t("voice.connecting")
    default:
      return t("voice.idle")
  }
}

/** Report a finding from the bay: hold and talk (or type), PartsPilot finds the work and parts,
 *  and nothing is added until the technician says "confirm" or taps the card. */
export function ReportSheet({
  open,
  onOpenChange,
  roNumber,
  t,
}: {
  open: boolean
  onOpenChange: (o: boolean) => void
  roNumber?: string
  t: T
}) {
  const turns = useAgent((s) => s.turns)
  const busy = useAgent((s) => s.busy)
  const phase = useVoice((s) => s.phase)
  const heard = useVoice((s) => s.heard)
  const armed = useVoice((s) => s.armed)
  const [text, setText] = useState("")
  const recent = turns.slice(-2)
  const send = () => {
    const q = text.trim()
    if (!q || busy) return
    setText("")
    if (voiceConnected() && sendVoiceText(q)) return
    void ask(q, "tech", () => {})
  }

  return (
    <Sheet
      open={open}
      onOpenChange={(o) => {
        if (!o) endVoice() // the mic is only open while this sheet is
        onOpenChange(o)
      }}
    >
      <SheetContent side="bottom" className="mx-auto max-h-[92dvh] max-w-md overflow-auto rounded-t-2xl px-4 pb-6">
        <SheetHeader className="px-0">
          <SheetTitle>{t("report.title")}</SheetTitle>
          <SheetDescription>{t("report.hint")}</SheetDescription>
        </SheetHeader>

        <div className="flex flex-col items-center gap-3 py-2">
          <BigMic label={t("report.hold")} />
          <p className="text-sm font-medium text-foreground" aria-live="polite">
            {phaseLabel(phase, t)}
          </p>
          <p className={cn("min-h-5 text-center text-sm text-fg-2", !heard && "text-fg-4 italic")}>
            {heard ? `“${heard}”` : `“${t("report.example", { ro: roNumber ?? "4460" })}”`}
          </p>
          {armed && (
            <div className="ring-ai w-full rounded-md px-3 py-2 text-xs">
              <span className="font-medium text-foreground">{t("voice.say")}</span>
              <span className="block truncate text-fg-2">{armed.label}</span>
            </div>
          )}
        </div>

        {recent.length > 0 && (
          <ol className="space-y-4 border-t border-border pt-4" aria-label="PartsPilot">
            {recent.map((turn) => (
              <li key={turn.id} className="space-y-2">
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
              </li>
            ))}
          </ol>
        )}

        <form
          className="flex gap-2 border-t border-border pt-4"
          onSubmit={(e) => {
            e.preventDefault()
            send()
          }}
        >
          <Input
            value={text}
            onChange={(e) => setText(e.target.value.slice(0, 500))}
            placeholder={t("report.example", { ro: roNumber ?? "4460" })}
            aria-label={t("report.typed")}
            className="h-11"
          />
          <Button type="submit" size="icon" className="size-11" aria-label={t("report.send")} disabled={!text.trim() || busy}>
            <ArrowUpIcon weight="bold" />
          </Button>
        </form>
      </SheetContent>
    </Sheet>
  )
}
