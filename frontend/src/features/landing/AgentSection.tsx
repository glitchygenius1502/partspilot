import { BrainIcon, ChatsCircleIcon, CheckIcon, FingerprintIcon, HeadsetIcon, MicrophoneIcon, PlugsConnectedIcon, ShieldCheckIcon } from "@phosphor-icons/react"
import { motion } from "motion/react"

import { AiMark } from "@/components/brand/AiMark"
import type { S } from "@/lib/api/types"

import { Aurora } from "@/components/brand/Backdrop"
import { Reveal, SectionHead } from "./Reveal"

type Summary = S["PublicSummary"]
const pct = (v: number) => `${Math.round(v * 100)}%`

function Wave() {
  // A voice level meter: the bars breathe while someone talks.
  return (
    <span className="flex h-4 items-center gap-[3px]" aria-hidden="true">
      {[0.5, 0.9, 0.6, 1, 0.7, 0.4, 0.8, 0.55].map((h, i) => (
        <motion.span
          key={i}
          className="w-[3px] rounded-full bg-primary-foreground/80"
          animate={{ height: [`${h * 40}%`, `${h * 100}%`, `${h * 40}%`] }}
          transition={{ duration: 0.9 + i * 0.07, repeat: Infinity, ease: "easeInOut" }}
        />
      ))}
    </span>
  )
}

/** A real exchange, as the advisor would see it: speech in, a booking drafted, "confirm" out. */
function Conversation() {
  return (
    <div className="glass relative rounded-3xl p-5 shadow-[0_40px_100px_-30px_rgb(0_0_0/0.7)]">
      <div className="flex items-center gap-2 border-b border-[var(--glass-line)] pb-3 text-sm">
        <AiMark className="size-4" />
        <span className="font-medium">PartsPilot</span>
        <span className="rounded-full border border-[var(--glass-line)] px-2 py-0.5 text-2xs text-fg-3">Gemini Live · voice</span>
        <span className="ml-auto font-mono text-2xs text-fg-3">EN · ES · HI</span>
      </div>
      <div className="space-y-3 pt-4">
        <Reveal className="ml-auto flex w-fit max-w-[85%] items-center gap-2.5 rounded-2xl rounded-br-sm bg-brand px-3.5 py-2.5 text-sm text-primary-foreground">
          <MicrophoneIcon weight="fill" className="size-4 shrink-0" />
          <span>Walk-in, 2019 Camry, oil change and tire rotation, customer waiting.</span>
          <Wave />
        </Reveal>
        <Reveal delay={0.25} className="max-w-[92%] space-y-2.5">
          <div className="flex items-center gap-1.5 text-2xs text-fg-3">
            <span className="rounded-full border border-border px-1.5 py-0.5 font-mono">quote_visit</span>
            <span>checked bays, techs and parts</span>
          </div>
          <p className="text-sm leading-relaxed text-fg-2">
            Parts are on the shelf. Luis can take it in Express 1 at <span className="font-medium text-foreground">8:00 AM</span>, ready by{" "}
            <span className="font-medium text-foreground">9:05 AM</span>. Say “confirm” to book it.
          </p>
          <div className="ring-ai rounded-xl p-3">
            <div className="text-2xs font-medium tracking-wide text-fg-3 uppercase">Booking · RO 5001</div>
            <div className="mt-1 text-sm font-medium">2019 Toyota Camry · waiting</div>
            <div className="mt-0.5 font-mono text-xs text-fg-3 tabular">8:00–9:05 AM · Luis Ortega · Express 1</div>
            <div className="mt-2.5 flex items-center gap-2">
              <span className="inline-flex items-center gap-1 rounded-md bg-brand px-2 py-1 text-xs font-medium text-primary-foreground">
                <CheckIcon weight="bold" className="size-3" /> Confirm
              </span>
              <span className="text-2xs text-fg-3">Only a spoken “confirm” from this seat books it.</span>
            </div>
          </div>
        </Reveal>
      </div>
    </div>
  )
}

export function AgentSection({ s }: { s: Summary | undefined }) {
  const features = [
    { icon: ChatsCircleIcon, t: s ? `${pct(s.agent_tool_accuracy)} tool accuracy` : "Tool accuracy", b: s ? `${s.agent_cases} test questions in ${s.agent_languages} languages pick the right tool and arguments.` : "" },
    { icon: HeadsetIcon, t: "Voice, about 1 s to answer", b: "Talk over it to interrupt; it reads back before anything is done." },
    { icon: FingerprintIcon, t: "Nothing runs on a model's say-so", b: "A spoken confirm is checked against your words, the read-back and your role." },
    { icon: ShieldCheckIcon, t: "Customer names stay home", b: "Tools hand the model IDs and facts; names, phones and texts never leave the server." },
    { icon: BrainIcon, t: s ? `Learns: ${pct(1 - s.addon_brier.after / Math.max(1e-6, s.addon_brier.before))} better guesses` : "Learns from history", b: "Add-on rates learned from the store's own jobs beat the rules of thumb." },
    { icon: PlugsConnectedIcon, t: "Open to other agents (MCP)", b: "The same tools and guardrails for any agent platform." },
  ]
  return (
    <section id="agent" className="relative overflow-hidden border-b border-border bg-surface">
      <Aurora intensity={0.5} />
      <div className="relative mx-auto max-w-7xl px-5 py-24">
        <div className="grid items-center gap-14 lg:grid-cols-2">
          <div>
            <SectionHead
              eyebrow="Ask PartsPilot"
              title={
                <>
                  An agent that does the legwork <span className="text-grad">and never signs for you.</span>
                </>
              }
              lede="Type or talk, in English, Spanish or Hindi. It reads the shop through its tools, explains why a job is at risk, and prepares the transfer, the order, the text or the plan. Then it waits for a person."
            />
            <ul className="mt-10 grid gap-x-6 gap-y-5 sm:grid-cols-2">
              {features.map((f, i) => (
                <Reveal as="li" key={f.t} delay={i * 0.04} className="flex gap-3">
                  <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-brand-soft text-brand-ink">
                    <f.icon className="size-4" />
                  </span>
                  <span>
                    <span className="block text-sm font-semibold">{f.t}</span>
                    <span className="mt-0.5 block text-sm leading-relaxed text-fg-2">{f.b}</span>
                  </span>
                </Reveal>
              ))}
            </ul>
          </div>
          <Conversation />
        </div>
      </div>
    </section>
  )
}
