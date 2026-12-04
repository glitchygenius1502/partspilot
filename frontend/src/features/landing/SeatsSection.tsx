import { CarProfileIcon, DeviceMobileIcon, HeadsetIcon, PackageIcon, SquaresFourIcon, WrenchIcon } from "@phosphor-icons/react"
import { motion } from "motion/react"

import { Reveal, SectionHead } from "./Reveal"

const SEATS = [
  { icon: SquaresFourIcon, title: "Service manager", body: "Control Tower: bays, risks, the inbox and one-click re-plans." },
  { icon: PackageIcon, title: "Parts manager", body: "Transfer requests from sister stores, counts, what to stock." },
  { icon: HeadsetIcon, title: "Service advisor", body: "Walk-in quotes, and customer texts in their language." },
  { icon: WrenchIcon, title: "Technician", body: "My jobs, scan to confirm the pick, report a finding hands-free." },
  { icon: CarProfileIcon, title: "Lot associate", body: "Walk the lot by voice: one sentence becomes a recon job." },
  { icon: DeviceMobileIcon, title: "Customer", body: "A status link that answers back: approve work, take a loaner." },
]

function Phone({ src, alt, className, delay }: { src: string; alt: string; className?: string; delay: number }) {
  return (
    <motion.figure
      initial={{ opacity: 0, y: 40 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, amount: 0.3 }}
      transition={{ duration: 0.8, delay, ease: [0.16, 1, 0.3, 1] }}
      className={`absolute w-[23%] min-w-[120px] rounded-[1.6rem] border border-[var(--glass-line)] bg-black p-1.5 shadow-[0_30px_70px_-20px_rgb(0_0_0/0.8)] ${className ?? ""}`}
    >
      <img src={src} alt={alt} loading="lazy" decoding="async" width={520} height={1125} className="w-full rounded-[1.25rem]" />
    </motion.figure>
  )
}

export function SeatsSection() {
  return (
    <section className="relative overflow-hidden border-b border-border">
      <div className="mx-auto max-w-7xl px-5 py-24">
        <SectionHead
          eyebrow="One day, seven seats"
          title={
            <>
              Everyone in the shop gets <span className="text-grad">their own screen.</span>
            </>
          }
          lede="The same simulated day from every side of the counter: the office on a big screen, the bay and the lot on a phone, the customer on a text link. Switch seats at any time in the demo."
        />
        <div className="mt-14 grid items-center gap-12 lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]">
          <div className="relative pb-[18%]">
            <motion.figure
              initial={{ opacity: 0, y: 30 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true, amount: 0.3 }}
              transition={{ duration: 0.8, ease: [0.16, 1, 0.3, 1] }}
              className="glass rounded-2xl p-2 shadow-[0_40px_100px_-30px_rgb(0_0_0/0.7)]"
            >
              <img
                src="/landing/control-tower.webp"
                alt="The Control Tower: shortage radar, the bay board and the inbox"
                loading="lazy"
                decoding="async"
                width={1440}
                height={900}
                className="w-full rounded-xl"
              />
            </motion.figure>
            <Phone src="/landing/phone-tech.webp" alt="The technician's phone: the next job and its parts" className="right-[26%] -bottom-2 rotate-[-4deg]" delay={0.2} />
            <Phone src="/landing/phone-status.webp" alt="The customer's status page with a choice to approve" className="right-[3%] bottom-[6%] rotate-[3deg]" delay={0.35} />
          </div>
          <ul className="grid gap-3 sm:grid-cols-2">
            {SEATS.map((seat, i) => (
              <Reveal as="li" key={seat.title} delay={i * 0.05} className="group rounded-xl border border-border bg-surface/80 p-4 transition-colors hover:border-brand/50">
                <span className="flex size-9 items-center justify-center rounded-lg bg-brand-soft text-brand-ink transition-transform group-hover:scale-105">
                  <seat.icon className="size-5" />
                </span>
                <h3 className="mt-3 text-sm font-semibold">{seat.title}</h3>
                <p className="mt-1 text-sm leading-relaxed text-fg-2">{seat.body}</p>
              </Reveal>
            ))}
          </ul>
        </div>
      </div>
    </section>
  )
}
