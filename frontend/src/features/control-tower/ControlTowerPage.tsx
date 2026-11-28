import { PageHeader } from "@/components/common/PageHeader"
import { BayBoard } from "@/features/control-tower/BayBoard"
import { TechRoster } from "@/features/control-tower/TechRoster"
import { useLive } from "@/lib/live"
import { useBays, useStores, useTechnicians } from "@/lib/queries"
import { useViewStoreId } from "@/lib/ui"

function Stat({ label, value, tone }: { label: string; value: string; tone?: "danger" | "ok" }) {
  return (
    <div className="flex min-w-[132px] flex-col justify-center border-r border-border px-5 py-2.5 last:border-r-0">
      <span className="text-2xs font-medium tracking-wide text-fg-3 uppercase">{label}</span>
      <span
        className={
          tone === "danger"
            ? "font-mono text-lg font-medium text-danger tabular"
            : tone === "ok"
              ? "font-mono text-lg font-medium text-ok tabular"
              : "font-mono text-lg font-medium text-foreground tabular"
        }
      >
        {value}
      </span>
    </div>
  )
}

export function ControlTowerPage() {
  const storeId = useViewStoreId()
  const { data: stores } = useStores()
  const store = stores?.find((s) => s.id === storeId)
  const bays = useBays(storeId)
  const techs = useTechnicians(storeId)
  const clock = useLive((s) => s.clock)

  return (
    <div className="flex h-full min-h-0 flex-col">
      <PageHeader
        title="Control Tower"
        meta={
          store
            ? `${store.short_name} · ${bays.data?.length ?? "–"} bays · ${techs.data?.length ?? "–"} technicians`
            : undefined
        }
      />
      <div className="flex shrink-0 border-b border-border bg-surface">
        <Stat label="At risk" value="0" />
        <Stat label="Idle bay-hours" value="0.0" />
        <Stat label="Recovered today" value="$0" />
        <Stat label="Promises kept" value="–" />
      </div>
      <div className="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)_300px]">
        <div className="min-h-0 overflow-auto bg-surface">
          <BayBoard
            bays={bays.data}
            loading={bays.isLoading}
            clock={clock}
            openTime={store?.open_time ?? 450}
            closeTime={store?.close_time ?? 1080}
          />
        </div>
        <TechRoster techs={techs.data} loading={techs.isLoading} />
      </div>
    </div>
  )
}
