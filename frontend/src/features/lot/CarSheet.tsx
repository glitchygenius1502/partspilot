import { LockSimpleIcon, LockSimpleOpenIcon, ArrowsOutCardinalIcon, CheckIcon, EyeIcon, WrenchIcon } from "@phosphor-icons/react"
import { useState } from "react"
import { toast } from "sonner"

import { StatusDot } from "@/components/common/StatusDot"
import { Button } from "@/components/ui/button"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { Textarea } from "@/components/ui/textarea"
import { ApiError } from "@/lib/api/client"
import type { LotCar, LotStage, LotView } from "@/lib/api/types"
import type { Key } from "@/lib/i18n"
import { STAGE, useLotUpdate } from "@/lib/lot"
import { cn } from "@/lib/utils"

type T = (key: Key, vars?: Record<string, string | number>) => string
const CHIPS: Key[] = ["lot.chip.wipers", "lot.chip.cabin", "lot.chip.battery", "lot.chip.brakes", "lot.chip.detail", "lot.chip.ding"]

/** One car: where it is, what stage it's in, and the three things a lot walk does with it. */
export function CarSheet({
  car,
  view,
  storeId,
  onClose,
  t,
  side = "bottom",
  extra,
}: {
  car: LotCar | null
  view: LotView | undefined
  storeId: string
  onClose: () => void
  t: T
  side?: "bottom" | "right"
  extra?: (car: LotCar) => React.ReactNode // the office adds "Open the recon RO"
}) {
  const log = useLotUpdate(storeId)
  const [mode, setMode] = useState<"none" | "work" | "move">("none")
  const [findings, setFindings] = useState("")
  const [zone, setZone] = useState<"A" | "B">("B")
  const [row, setRow] = useState(1)
  const [spot, setSpot] = useState(1)
  const stock = car?.kind !== "service"

  const done = (msg: string) => {
    toast.success(t("lot.saved", { stock: car?.stock_no ?? "" }), { description: msg })
    setMode("none")
    setFindings("")
    onClose()
  }
  const fail = (e: unknown) => toast.error(e instanceof ApiError ? e.detail : String(e))
  const send = (body: { findings?: string; zone?: "A" | "B"; row?: number; spot?: number; hold?: boolean }) =>
    car && log.mutate({ stock_no: car.stock_no, ...body }, { onSuccess: (o) => done([o.summary, ...o.parts].join(" ")), onError: fail })

  const zones = view?.zones ?? {}
  const [, rows, perRow] = zones[zone] ?? ["", 4, 9]
  const free = (z: string, r: number, s: number) => !view?.cars.some((c) => c.zone === z && c.row === r && c.spot === s)

  return (
    <Sheet
      open={!!car}
      onOpenChange={(o) => {
        if (!o) {
          setMode("none")
          onClose()
        }
      }}
    >
      <SheetContent side={side} className={side === "bottom" ? "mx-auto max-h-[92dvh] max-w-md overflow-auto rounded-t-2xl px-4 pb-6" : "w-full overflow-auto px-5 pb-6 sm:max-w-md"}>
        {car && (
          <>
            <SheetHeader className="px-0">
              <SheetTitle className="flex items-baseline gap-2">
                <span className="font-mono">{car.stock_no}</span>
                <span className="text-base font-normal text-fg-2">{car.label}</span>
              </SheetTitle>
              <SheetDescription className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <span className="flex items-center gap-1.5">
                  <StatusDot tone={STAGE[car.stage as LotStage].tone} />
                  {t(`lot.stage.${car.stage}` as Key)}
                </span>
                <span className="font-mono text-foreground">{car.place}</span>
                {car.color && <span>{car.color}</span>}
              </SheetDescription>
            </SheetHeader>

            <dl className="grid grid-cols-2 gap-x-4 gap-y-2 rounded-lg border border-border bg-surface px-3 py-2.5 text-xs">
              <div>
                <dt className="text-fg-3">{car.seen_days_ago === 0 ? t("lot.seenToday") : t("lot.seenDays", { n: car.seen_days_ago })}</dt>
                <dd className="font-mono text-fg-2">VIN …{car.vin.slice(-8)}</dd>
              </div>
              <div>
                <dt className="text-fg-3">{stock ? t("lot.daysOnLot", { n: car.days_on_lot }) : car.recon_ro_number && `RO ${car.recon_ro_number}`}</dt>
                <dd className="font-mono text-fg-2 tabular">{t("lot.miles", { n: car.mileage.toLocaleString("en-IN") })}</dd>
              </div>
              {car.recon_note && (
                <div className="col-span-2">
                  <dt className="text-fg-3">{car.recon_ro_number ? t("lot.openRo", { ro: car.recon_ro_number }) : t("lot.needsWork")}</dt>
                  <dd className="text-foreground">{car.recon_note}</dd>
                </div>
              )}
              {car.last_note && (
                <div className="col-span-2">
                  <dd className="text-fg-2 italic">“{car.last_note}”</dd>
                </div>
              )}
              {car.cosmetic.length > 0 && (
                <div className="col-span-2">
                  <dt className="text-fg-3">{t("lot.cosmetic")}</dt>
                  <dd className="text-fg-2">{car.cosmetic.join(", ")}</dd>
                </div>
              )}
            </dl>

            {extra?.(car)}
            {stock && (
              <div className="mt-4 space-y-3">
                <div className="grid grid-cols-3 gap-2">
                  <Button variant="outline" className="h-12 flex-col gap-0.5 text-xs" disabled={log.isPending} onClick={() => send({})}>
                    <EyeIcon className="size-5" /> {t("lot.seenHere")}
                  </Button>
                  <Button
                    variant="outline"
                    className={cn("h-12 flex-col gap-0.5 text-xs", mode === "work" && "border-brand bg-brand-soft")}
                    aria-pressed={mode === "work"}
                    onClick={() => setMode(mode === "work" ? "none" : "work")}
                  >
                    <WrenchIcon className="size-5" /> {t("lot.needs")}
                  </Button>
                  <Button
                    variant="outline"
                    className={cn("h-12 flex-col gap-0.5 text-xs", mode === "move" && "border-brand bg-brand-soft")}
                    aria-pressed={mode === "move"}
                    onClick={() => {
                      setZone(car.zone === "A" ? "A" : "B")
                      setMode(mode === "move" ? "none" : "move")
                    }}
                  >
                    <ArrowsOutCardinalIcon className="size-5" /> {t("lot.moved")}
                  </Button>
                </div>
                {car.stage !== "sold" && (
                  <Button
                    variant="ghost"
                    size="sm"
                    className="w-full justify-center text-fg-2"
                    disabled={log.isPending}
                    onClick={() => send({ hold: car.stage !== "hold" })}
                  >
                    {car.stage === "hold" ? <LockSimpleOpenIcon /> : <LockSimpleIcon />}
                    {car.stage === "hold" ? t("lot.unhold") : t("lot.putOnHold")}
                  </Button>
                )}

                {mode === "work" && (
                  <form
                    className="space-y-2"
                    onSubmit={(e) => {
                      e.preventDefault()
                      if (findings.trim()) send({ findings: findings.trim() })
                    }}
                  >
                    <Label htmlFor="lot-findings">{t("lot.findingsLabel")}</Label>
                    <Textarea
                      id="lot-findings"
                      value={findings}
                      onChange={(e) => setFindings(e.target.value.slice(0, 280))}
                      rows={2}
                      placeholder={t("lot.findingsPlaceholder")}
                    />
                    <div className="flex flex-wrap gap-1.5">
                      {CHIPS.map((k) => (
                        <button
                          key={k}
                          type="button"
                          onClick={() => setFindings((v) => (v ? `${v}, ${t(k).toLowerCase()}` : t(k)))}
                          className="rounded-full border border-border px-2.5 py-1 text-xs text-fg-2 hover:border-border-strong hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
                        >
                          {t(k)}
                        </button>
                      ))}
                    </div>
                    <Button type="submit" className="h-11 w-full" disabled={!findings.trim() || log.isPending}>
                      <CheckIcon /> {t("lot.save")}
                    </Button>
                  </form>
                )}

                {mode === "move" && (
                  <form
                    className="space-y-2"
                    onSubmit={(e) => {
                      e.preventDefault()
                      send({ zone, row, spot })
                    }}
                  >
                    <Label>{t("lot.moveTo")}</Label>
                    <div className="grid grid-cols-3 gap-2">
                      <Select value={zone} onValueChange={(v) => setZone(v as "A" | "B")}>
                        <SelectTrigger aria-label="Zone" className="w-full">
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          {(["A", "B"] as const).map((z) => (
                            <SelectItem key={z} value={z}>
                              {z} · {t(`lot.zone.${z}` as Key)}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                      <Select value={String(row)} onValueChange={(v) => setRow(Number(v))}>
                        <SelectTrigger aria-label={t("lot.row")} className="w-full">
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          {Array.from({ length: rows }, (_, i) => (
                            <SelectItem key={i} value={String(i + 1)}>
                              {t("lot.row")} {i + 1}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                      <Select value={String(spot)} onValueChange={(v) => setSpot(Number(v))}>
                        <SelectTrigger aria-label={t("lot.spot")} className="w-full">
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          {Array.from({ length: perRow }, (_, i) => (
                            <SelectItem key={i} value={String(i + 1)} disabled={!free(zone, row, i + 1)}>
                              {t("lot.spot")} {i + 1}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>
                    <Button type="submit" className="h-11 w-full" disabled={log.isPending || !free(zone, row, spot)}>
                      <CheckIcon /> {t("lot.moveTo")} {zone}
                      {row}-{String(spot).padStart(2, "0")}
                    </Button>
                  </form>
                )}
              </div>
            )}
          </>
        )}
      </SheetContent>
    </Sheet>
  )
}
