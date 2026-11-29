import { useStory } from "@/lib/story"

/** The seat-switch title card story mode shows between seats. */
export function SeatSwitch() {
  const card = useStory((s) => s.seatCard)
  return (
    <div className="grid min-h-dvh place-items-center bg-background">
      {card && (
        <div className="text-center motion-safe:animate-in motion-safe:fade-in-0 motion-safe:zoom-in-95">
          <p className="text-2xs font-medium tracking-[0.2em] text-fg-3 uppercase">Now in the seat of</p>
          <p className="mt-3 text-3xl font-semibold tracking-[-0.02em] text-foreground">{card.name}</p>
          <p className="mt-1 text-base text-fg-2">{card.title}</p>
          <p className="mx-auto mt-4 max-w-sm text-sm text-fg-3">{card.description}</p>
        </div>
      )}
    </div>
  )
}
