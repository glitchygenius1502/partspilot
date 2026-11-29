import { MicrophoneIcon, MicrophoneSlashIcon, WaveformIcon, XIcon } from "@phosphor-icons/react"
import { AnimatePresence, motion } from "motion/react"
import type { KeyboardEvent as ReactKeyboardEvent, PointerEvent as ReactPointerEvent } from "react"

import { Button } from "@/components/ui/button"
import { useActions } from "@/lib/governance"
import { useSession } from "@/lib/session"
import { cn } from "@/lib/utils"
import { endVoice, pressEnd, pressStart, setVoiceLang, useVoice, type VoiceLang } from "@/lib/voice"

import { VoiceOrb } from "./VoiceOrb"

const LANGS: { id: VoiceLang; label: string; name: string }[] = [
  { id: "en-US", label: "EN", name: "English" },
  { id: "es-US", label: "ES", name: "Español" },
  { id: "hi-IN", label: "HI", name: "हिन्दी" },
]

/** Pointer and keyboard handlers for a hold-to-talk control (a quick tap toggles hands-free). */
function usePressToTalk() {
  const down = (e: ReactPointerEvent<HTMLButtonElement>) => {
    if (e.button !== 0) return
    e.preventDefault()
    e.currentTarget.setPointerCapture(e.pointerId)
    void pressStart()
  }
  const up = (e: ReactPointerEvent<HTMLButtonElement>) => {
    if (e.currentTarget.hasPointerCapture(e.pointerId)) e.currentTarget.releasePointerCapture(e.pointerId)
    pressEnd()
  }
  const key = (e: ReactKeyboardEvent<HTMLButtonElement>, isDown: boolean) => {
    if (e.key !== " " && e.key !== "Enter") return
    e.preventDefault()
    if (isDown && !e.repeat) void pressStart()
    if (!isDown) pressEnd()
  }
  return {
    onPointerDown: down,
    onPointerUp: up,
    onPointerCancel: up,
    onKeyDown: (e: ReactKeyboardEvent<HTMLButtonElement>) => key(e, true),
    onKeyUp: (e: ReactKeyboardEvent<HTMLButtonElement>) => key(e, false),
    onContextMenu: (e: React.MouseEvent) => e.preventDefault(),
  }
}

/** Hold to talk; tap for hands-free. Space works the same while the dock is open. */
export function MicButton({ disabled }: { disabled?: boolean }) {
  const phase = useVoice((s) => s.phase)
  const holding = useVoice((s) => s.holding)
  const handsFree = useVoice((s) => s.handsFree)
  const hot = holding || phase === "listening"
  const press = usePressToTalk()
  return (
    <button
      type="button"
      disabled={disabled}
      {...press}
      aria-label={handsFree ? "Hands-free is on. Tap to turn it off" : "Hold to talk, or tap for hands-free"}
      aria-pressed={handsFree}
      title="Hold to talk · tap for hands-free · or hold Space"
      className={cn(
        "relative inline-flex size-7 shrink-0 touch-none items-center justify-center rounded-md transition-colors select-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none disabled:opacity-40",
        hot ? "bg-ai-1 text-white" : handsFree ? "ring-ai text-foreground" : "text-fg-2 hover:bg-surface-2 hover:text-foreground"
      )}
    >
      {hot && <span className="absolute inset-0 animate-ping rounded-md bg-ai-1/40 [animation-duration:1.6s]" aria-hidden="true" />}
      <MicrophoneIcon className="relative size-4" weight={hot ? "fill" : "regular"} />
    </button>
  )
}

/** The phone-sized version: one big, gloved-thumb-friendly button with the orb inside. */
export function BigMic({ label, className }: { label: string; className?: string }) {
  const phase = useVoice((s) => s.phase)
  const holding = useVoice((s) => s.holding)
  const handsFree = useVoice((s) => s.handsFree)
  const active = phase !== "off" && phase !== "ready"
  const press = usePressToTalk()
  return (
    <button
      type="button"
      {...press}
      aria-label={label}
      aria-pressed={handsFree}
      className={cn(
        "relative grid size-24 shrink-0 touch-none place-items-center rounded-full bg-surface transition-transform select-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background focus-visible:outline-none",
        "ring-ai shadow-float",
        holding && "scale-95",
        className
      )}
    >
      {active ? <VoiceOrb size={72} /> : <MicrophoneIcon className="size-9 text-foreground" weight="fill" />}
    </button>
  )
}

function label(phase: string, handsFree: boolean, engine: string | null): string {
  switch (phase) {
    case "connecting":
      return "Connecting to Gemini Live…"
    case "listening":
      return handsFree ? "Listening · hands-free" : "Listening…"
    case "thinking":
      return "Working on it…"
    case "speaking":
      return handsFree ? "Speaking · just talk to interrupt" : "Speaking · hold the mic to interrupt"
    default:
      if (engine === "browser") return "Hold the mic or Space and talk"
      return handsFree ? "Hands-free is on · just talk" : "Hold the mic or Space to talk · tap for hands-free"
  }
}

/** The live strip above the composer while voice is on: who's talking, what was heard, what's armed. */
export function VoiceBar() {
  const phase = useVoice((s) => s.phase)
  const engine = useVoice((s) => s.engine)
  const handsFree = useVoice((s) => s.handsFree)
  const heard = useVoice((s) => s.heard)
  const armedNotice = useVoice((s) => s.armed)
  const decided = useVoice((s) => (armedNotice ? s.decided[armedNotice.ref] : undefined))
  const ownStore = useSession((s) => s.persona?.store_id ?? "")
  const { data: actions } = useActions(armedNotice?.store_id || ownStore, armedNotice?.kind === "action")
  // Once it's decided some other way (a click, the inbox), the spoken prompt goes away.
  const clicked =
    armedNotice?.kind === "action" && actions?.some((a) => a.id === armedNotice.ref && a.status !== "pending_approval")
  const armed = armedNotice && !decided && !clicked ? armedNotice : null
  const notice = useVoice((s) => s.notice)
  const lang = useVoice((s) => s.lang)
  const on = phase !== "off"

  return (
    <AnimatePresence initial={false}>
      {(on || notice) && (
        <motion.section
          key="voice"
          aria-label="Voice"
          initial={{ height: 0, opacity: 0 }}
          animate={{ height: "auto", opacity: 1 }}
          exit={{ height: 0, opacity: 0 }}
          transition={{ duration: 0.16 }}
          className="overflow-hidden border-t border-border bg-surface"
        >
          <div className="flex items-start gap-3 px-4 py-3">
            <VoiceOrb size={40} className="mt-0.5" />
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2">
                <p className="truncate text-sm font-medium text-foreground" aria-live="polite">
                  {on ? label(phase, handsFree, engine) : "Voice is off"}
                </p>
                <span className="ml-auto shrink-0 text-2xs text-fg-4">
                  {engine === "browser" ? "Browser speech" : engine === "live" ? "Gemini Live" : ""}
                </span>
              </div>
              {heard ? (
                <p className="mt-0.5 line-clamp-2 text-xs text-fg-2">“{heard}”</p>
              ) : notice && !on ? (
                <p className="mt-0.5 text-xs text-fg-3">{notice}</p>
              ) : engine === "browser" ? (
                <p className="mt-0.5 text-xs text-fg-3">{notice ?? "Pick the language you'll speak:"}</p>
              ) : null}
              {armed && (
                <div className="ring-ai mt-2 rounded-md px-2.5 py-1.5 text-xs">
                  <span className="font-medium text-foreground">Say “confirm” or “cancel”</span>
                  <span className="block truncate text-fg-2">{armed.label}</span>
                </div>
              )}
              {engine === "browser" && (
                <div className="mt-2 inline-flex rounded-md border border-border p-0.5" role="radiogroup" aria-label="Speaking language">
                  {LANGS.map((l) => (
                    <button
                      key={l.id}
                      type="button"
                      role="radio"
                      aria-checked={lang === l.id}
                      title={l.name}
                      onClick={() => setVoiceLang(l.id)}
                      className={cn(
                        "rounded-sm px-2 py-0.5 text-2xs font-medium",
                        lang === l.id ? "bg-surface-3 text-foreground" : "text-fg-3 hover:text-foreground"
                      )}
                    >
                      {l.label}
                    </button>
                  ))}
                </div>
              )}
            </div>
            {on ? (
              <Button size="icon-sm" variant="ghost" aria-label="Turn voice off" onClick={endVoice}>
                <MicrophoneSlashIcon />
              </Button>
            ) : (
              <Button size="icon-sm" variant="ghost" aria-label="Dismiss" onClick={() => useVoice.setState({ notice: null })}>
                <XIcon />
              </Button>
            )}
          </div>
        </motion.section>
      )}
    </AnimatePresence>
  )
}

/** Small marker on a spoken turn's bubble. */
export function SpokenMark() {
  return <WaveformIcon className="mr-1 inline size-3.5 -translate-y-px text-fg-3" aria-label="Spoken" />
}
