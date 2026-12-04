import { cn } from "@/lib/utils"

/** Slow-drifting light behind a section: brand teal, ARC blue and a touch of violet. */
export function Aurora({ className, intensity = 1 }: { className?: string; intensity?: number }) {
  const a = (v: number) => `${Math.round(v * intensity)}%`
  return (
    <div aria-hidden="true" className={cn("pointer-events-none absolute inset-0 overflow-hidden", className)}>
      <div
        className="absolute -top-48 left-[4%] h-[560px] w-[760px] rounded-full will-change-transform motion-safe:[animation:aurora_22s_ease-in-out_infinite]"
        style={{ background: `radial-gradient(closest-side, color-mix(in oklab, var(--brand) ${a(34)}, transparent), transparent)` }}
      />
      <div
        className="absolute -top-24 right-[2%] h-[520px] w-[700px] rounded-full will-change-transform motion-safe:[animation:aurora_26s_ease-in-out_-8s_infinite]"
        style={{ background: `radial-gradient(closest-side, color-mix(in oklab, var(--ai-1) ${a(28)}, transparent), transparent)` }}
      />
      <div
        className="absolute top-[38%] left-[38%] h-[420px] w-[620px] rounded-full will-change-transform motion-safe:[animation:aurora_30s_ease-in-out_-14s_infinite]"
        style={{ background: `radial-gradient(closest-side, color-mix(in oklab, var(--ai-3) ${a(20)}, transparent), transparent)` }}
      />
    </div>
  )
}

/** A fine grid that fades out from one corner. */
export function Grid({ className }: { className?: string }) {
  return (
    <div
      aria-hidden="true"
      className={cn(
        "hairline-grid pointer-events-none absolute inset-0 [background-size:64px_64px] opacity-60 [mask-image:radial-gradient(ellipse_at_30%_0%,black,transparent_70%)]",
        className
      )}
    />
  )
}

