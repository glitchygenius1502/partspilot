import { ArrowLeftIcon, CarProfileIcon, CheckIcon, MagnifyingGlassIcon } from "@phosphor-icons/react"
import { useEffect, useMemo, useState } from "react"
import { toast } from "sonner"

import { AiMark } from "@/components/brand/AiMark"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Sheet, SheetContent, SheetDescription, SheetFooter, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { Textarea } from "@/components/ui/textarea"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { ApiError } from "@/lib/api/client"
import type { Quote } from "@/lib/api/types"
import { CONCERN_CHIPS, useBookVisit, useQuoteVisit, useVehicles } from "@/lib/intake"
import { fmtClock } from "@/lib/time"

import { OptionPicker, QuoteSummary } from "./QuoteView"

const LANGS = [
  { id: "en", label: "English" },
  { id: "es", label: "Español" },
  { id: "hi", label: "हिन्दी" },
] as const

/** Walk-in or same-day visit: describe the car and the concern, see what it really takes (work,
 *  parts, a slot that keeps the promise), then book. Nothing is written until "Book". */
export function WalkInSheet({
  open,
  onOpenChange,
  storeId,
  onBooked,
}: {
  open: boolean
  onOpenChange: (o: boolean) => void
  storeId: string
  onBooked: (roId: string) => void // must also close the sheet
}) {
  const { data: vehicles } = useVehicles()
  const quoteVisit = useQuoteVisit(storeId)
  const book = useBookVisit(storeId)
  const [model, setModel] = useState("Camry")
  const [year, setYear] = useState(2019)
  const [concern, setConcern] = useState("")
  const [waiter, setWaiter] = useState(true)
  const [quote, setQuote] = useState<Quote | null>(null)
  const [option, setOption] = useState<string | null>(null)
  const [customer, setCustomer] = useState("")
  const [lang, setLang] = useState<"en" | "es" | "hi">("en")
  const years = useMemo(() => vehicles?.find((v) => v.model === model)?.years ?? [], [vehicles, model])

  const yr = years.includes(year) ? year : (years[Math.max(0, years.length - 3)] ?? year) // a year the model was made

  const reset = () => {
    setQuote(null)
    setOption(null)
    setCustomer("")
    quoteVisit.reset()
  }
  useEffect(() => {
    if (!open) {
      const id = window.setTimeout(() => {
        reset()
        setConcern("")
      }, 200)
      return () => window.clearTimeout(id)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open])

  const check = () =>
    quoteVisit.mutate(
      { model, year: yr, concern: concern.trim(), waiter, ops: [] },
      {
        onSuccess: (q) => {
          setQuote(q)
          setOption(q.options[0]?.id ?? null)
        },
      }
    )

  const submit = () => {
    if (!quote || !option) return
    book.mutate(
      { quote_id: quote.id, option_id: option as "soonest" | "least", customer: customer.trim() || "Walk-in", lang },
      {
        onSuccess: (b) => {
          toast.success(`RO ${b.ro_number} booked`, { description: [b.summary, b.dispatcher].filter(Boolean).join(" ") })
          onBooked(b.ro_id) // closes the sheet and opens the new RO
        },
        onError: (e) => {
          toast.error("Couldn't book it", { description: e instanceof ApiError ? e.detail : undefined })
          if (e instanceof ApiError && e.status === 409) check() // the day moved: show fresh options
        },
      }
    )
  }

  const chosen = quote?.options.find((o) => o.id === option)
  const nameOk = !customer || /^[A-Za-z][A-Za-z .'-]*$/.test(customer)

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent side="right" className="flex w-full flex-col gap-0 p-0 sm:max-w-md">
        <SheetHeader className="border-b border-border px-5 py-4">
          <SheetTitle className="flex items-center gap-2">
            <CarProfileIcon className="size-5 text-fg-2" /> New walk-in
          </SheetTitle>
          <SheetDescription>PartsPilot checks the work, the parts and a slot that keeps the promise. Nothing is booked until you say so.</SheetDescription>
        </SheetHeader>

        <div className="min-h-0 flex-1 space-y-5 overflow-y-auto px-5 py-4">
          {!quote ? (
            <form
              id="walkin-form"
              className="space-y-4"
              onSubmit={(e) => {
                e.preventDefault()
                check()
              }}
            >
              <div className="grid grid-cols-[1fr_7rem] gap-3">
                <div className="space-y-1.5">
                  <Label htmlFor="wi-model">Vehicle</Label>
                  <Select value={model} onValueChange={setModel}>
                    <SelectTrigger id="wi-model" className="w-full">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {(vehicles ?? []).map((v) => (
                        <SelectItem key={v.model} value={v.model}>
                          Toyota {v.label}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="wi-year">Year</Label>
                  <Select value={String(yr)} onValueChange={(v) => setYear(Number(v))}>
                    <SelectTrigger id="wi-year" className="w-full">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {years.map((y) => (
                        <SelectItem key={y} value={String(y)}>
                          {y}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="wi-concern">What's going on?</Label>
                <Textarea
                  id="wi-concern"
                  value={concern}
                  onChange={(e) => setConcern(e.target.value.slice(0, 280))}
                  rows={3}
                  placeholder="In the customer's words, e.g. brakes grinding when stopping"
                />
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {CONCERN_CHIPS.map((c) => (
                    <button
                      key={c}
                      type="button"
                      onClick={() => setConcern((v) => (v ? `${v}, ${c.toLowerCase()}` : c))}
                      className="rounded-full border border-border px-2.5 py-0.5 text-2xs text-fg-2 transition-colors hover:border-border-strong hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
                    >
                      {c}
                    </button>
                  ))}
                </div>
              </div>

              <div className="space-y-1.5">
                <Label>The customer is</Label>
                <ToggleGroup
                  type="single"
                  variant="outline"
                  value={waiter ? "wait" : "drop"}
                  onValueChange={(v) => v && setWaiter(v === "wait")}
                  className="w-full"
                >
                  <ToggleGroupItem value="wait" className="flex-1">
                    Waiting here
                  </ToggleGroupItem>
                  <ToggleGroupItem value="drop" className="flex-1">
                    Dropping it off
                  </ToggleGroupItem>
                </ToggleGroup>
              </div>
              {quoteVisit.error && (
                <p className="text-xs text-danger" role="alert">
                  {quoteVisit.error instanceof ApiError ? quoteVisit.error.detail : "Couldn't quote that."}
                </p>
              )}
            </form>
          ) : (
            <div className="space-y-5">
              <div className="flex items-center justify-between gap-2">
                <p className="text-sm font-medium text-foreground">
                  {quote.vehicle_label} · {quote.request.waiter ? "waiting" : "drop-off"}
                </p>
                <Button size="xs" variant="ghost" onClick={reset}>
                  <ArrowLeftIcon /> Edit
                </Button>
              </div>
              <QuoteSummary quote={quote} />
              {quote.options.length > 0 && (
                <section className="space-y-2">
                  <h3 className="text-2xs font-medium tracking-wide text-fg-3 uppercase">Pick a slot</h3>
                  <OptionPicker options={quote.options} value={option} onChange={setOption} disabled={book.isPending} />
                </section>
              )}
              {quote.options.length > 0 && (
                <section className="grid grid-cols-[1fr_8rem] gap-3">
                  <div className="space-y-1.5">
                    <Label htmlFor="wi-name">First name</Label>
                    <Input
                      id="wi-name"
                      value={customer}
                      onChange={(e) => setCustomer(e.target.value.slice(0, 40))}
                      placeholder="Walk-in"
                      aria-invalid={!nameOk}
                    />
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="wi-lang">Texts in</Label>
                    <Select value={lang} onValueChange={(v) => setLang(v as typeof lang)}>
                      <SelectTrigger id="wi-lang" className="w-full">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        {LANGS.map((l) => (
                          <SelectItem key={l.id} value={l.id}>
                            {l.label}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                  <p className="col-span-2 -mt-1 text-2xs text-fg-3">Demo data only: a first name, never a phone number or email.</p>
                </section>
              )}
            </div>
          )}
        </div>

        <SheetFooter className="border-t border-border px-5 py-3">
          {!quote ? (
            <Button type="submit" form="walkin-form" className="ring-ai w-full gap-2" variant="outline" disabled={quoteVisit.isPending || !vehicles}>
              {quoteVisit.isPending ? <AiMark active className="size-4" /> : <MagnifyingGlassIcon />}
              {quoteVisit.isPending ? "Checking bays, techs and parts…" : "Check bays & parts"}
            </Button>
          ) : quote.options.length ? (
            <Button className="w-full" data-primary-action onClick={submit} disabled={!chosen || !nameOk || book.isPending}>
              <CheckIcon />
              {book.isPending ? "Booking…" : chosen ? `Book for ${fmtClock(chosen.start)}, ready ${fmtClock(chosen.promise)}` : "Pick a slot"}
            </Button>
          ) : (
            <Button className="w-full" variant="outline" onClick={reset}>
              Try a different visit
            </Button>
          )}
        </SheetFooter>
      </SheetContent>
    </Sheet>
  )
}
