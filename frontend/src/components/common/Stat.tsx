import { cn } from "@/lib/utils"

/** A headline number in a page's stat strip: a label, the value, and a short hint. */
export function Stat({ label, value, hint, tone }: { label: string; value: string; hint?: string; tone?: "danger" | "warn" | "ok" }) {
  return (
    <div className="flex min-w-[150px] flex-col justify-center border-r border-border px-5 py-2.5">
      <span className="text-2xs font-medium tracking-wide text-fg-3 uppercase">{label}</span>
      <span className="flex items-baseline gap-2">
        <span
          className={cn(
            "font-mono text-lg font-medium tabular",
            tone === "danger" ? "text-danger" : tone === "warn" ? "text-warn" : tone === "ok" ? "text-ok" : "text-foreground"
          )}
        >
          {value}
        </span>
        {hint && <span className="truncate text-2xs text-fg-3">{hint}</span>}
      </span>
    </div>
  )
}
