import * as React from "react"
import { cva, type VariantProps } from "class-variance-authority"
import { cn } from "@/lib/utils"
import { Slot } from "radix-ui"

const badgeVariants = cva(
  "group/badge inline-flex h-5 w-fit shrink-0 items-center justify-center gap-1 overflow-hidden rounded-sm border border-transparent px-1.5 text-2xs font-medium whitespace-nowrap tabular transition-colors [&>svg]:pointer-events-none [&>svg]:size-3!",
  {
    variants: {
      variant: {
        default: "bg-surface-2 text-fg-2",
        brand: "bg-brand-soft text-brand-ink",
        ok: "bg-ok-soft text-ok",
        warn: "bg-warn-soft text-warn",
        danger: "bg-danger-soft text-danger",
        info: "bg-info-soft text-info",
        outline: "border-border-strong text-fg-2",
        ai: "border-[color-mix(in_oklab,var(--ai-2)_45%,transparent)] bg-[color-mix(in_oklab,var(--ai-2)_9%,transparent)] text-foreground", // the full gradient ring is kept for live drafts and Ask
        secondary: "bg-surface-3 text-foreground",
        destructive: "bg-danger-soft text-danger",
        ghost: "text-fg-3 hover:bg-surface-2",
        link: "text-brand-ink underline-offset-4 hover:underline",
      },
    },
    defaultVariants: {
      variant: "default",
    },
  }
)

function Badge({
  className,
  variant = "default",
  asChild = false,
  ...props
}: React.ComponentProps<"span"> &
  VariantProps<typeof badgeVariants> & { asChild?: boolean }) {
  const Comp = asChild ? Slot.Root : "span"

  return (
    <Comp
      data-slot="badge"
      data-variant={variant}
      className={cn(badgeVariants({ variant }), className)}
      {...props}
    />
  )
}

export { Badge, badgeVariants }
