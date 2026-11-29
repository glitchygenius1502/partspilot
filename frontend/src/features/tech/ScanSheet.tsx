import { BarcodeIcon, CameraIcon, CheckCircleIcon, WarningCircleIcon, XCircleIcon } from "@phosphor-icons/react"
import { useEffect, useRef, useState } from "react"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { ApiError } from "@/lib/api/client"
import type { ScanOut, TechJob } from "@/lib/api/types"
import type { Key } from "@/lib/i18n"
import { useScan } from "@/lib/tech"
import { cn } from "@/lib/utils"

type T = (key: Key, vars?: Record<string, string | number>) => string

interface Detected {
  rawValue: string
}
interface Detector {
  detect(source: HTMLVideoElement): Promise<Detected[]>
}
type DetectorCtor = new (opts: { formats: string[] }) => Detector

function detectorCtor(): DetectorCtor | null {
  return (window as unknown as { BarcodeDetector?: DetectorCtor }).BarcodeDetector ?? null
}

/** The phone's back camera, read for a part barcode a few times a second, until one is found. */
function useBarcodeCamera(on: boolean, onCode: (code: string) => void) {
  const video = useRef<HTMLVideoElement>(null)
  const [error, setError] = useState<string | null>(null)
  const handler = useRef(onCode)
  useEffect(() => {
    handler.current = onCode
  }, [onCode])
  useEffect(() => {
    const Ctor = detectorCtor()
    if (!on || !Ctor) return
    let stream: MediaStream | null = null
    let timer = 0
    let stopped = false
    const run = async () => {
      try {
        stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" }, audio: false })
        if (stopped || !video.current) return
        video.current.srcObject = stream
        await video.current.play()
        const detector = new Ctor({ formats: ["code_128", "code_39", "ean_13", "upc_a", "qr_code", "data_matrix"] })
        const tick = async () => {
          if (stopped || !video.current) return
          const found = await detector.detect(video.current).catch(() => [])
          if (found[0]?.rawValue) handler.current(found[0].rawValue)
          else timer = window.setTimeout(tick, 250)
        }
        void tick()
      } catch {
        setError("camera")
      }
    }
    void run()
    return () => {
      stopped = true
      window.clearTimeout(timer)
      stream?.getTracks().forEach((t) => t.stop())
    }
  }, [on])
  return { video, error, supported: !!detectorCtor() }
}

const WRONG_PART = ["04465-06135", "90915-25100"] // a pad set, else an oil filter: whichever isn't on the job

function message(out: ScanOut, t: T): string {
  const part = out.part ?? out.part_no ?? ""
  const line = (out.line ?? "").toLowerCase()
  const text = t(`scan.${out.result}` as Key, { part, line, ro: out.other_ro ?? "" })
  return out.result === "wrong" && out.needs.length
    ? `${text} ${t("scan.needs", { needs: out.needs.slice(0, 4).join(", ") })}`
    : text
}

/** Scan to confirm the pick: the right part gets a check; the wrong one is caught before it goes in. */
export function ScanSheet({ open, onOpenChange, job, t }: { open: boolean; onOpenChange: (o: boolean) => void; job: TechJob; t: T }) {
  const scan = useScan(job.ro_id)
  const [code, setCode] = useState("")
  const [camera, setCamera] = useState(false)
  const [result, setResult] = useState<ScanOut | null>(null)
  const check = (raw: string) => {
    const value = raw.trim()
    if (!value || scan.isPending) return
    setCamera(false)
    scan.mutate(value, {
      onSuccess: (out) => setResult(out),
      onError: (e) =>
        setResult({
          result: "unknown",
          message: e instanceof ApiError ? e.detail : String(e),
          needs: [],
          part: null,
          part_no: null,
          line: null,
          line_id: null,
          other_ro: null,
        }),
    })
  }
  const cam = useBarcodeCamera(open && camera, check)
  const parts = job.lines.flatMap((l) => l.parts)
  const wrong = WRONG_PART.find((p) => !parts.some((x) => x.part_no === p)) ?? WRONG_PART[0]!
  const tone =
    result?.result === "right" || result?.result === "equivalent"
      ? { cls: "border-ok/40 bg-ok-soft text-foreground", icon: <CheckCircleIcon weight="fill" className="size-5 text-ok" /> }
      : result?.result === "other_job"
        ? { cls: "border-warn/40 bg-warn-soft text-foreground", icon: <WarningCircleIcon weight="fill" className="size-5 text-warn" /> }
        : { cls: "border-danger/40 bg-danger-soft text-foreground", icon: <XCircleIcon weight="fill" className="size-5 text-danger" /> }

  return (
    <Sheet
      open={open}
      onOpenChange={(o) => {
        if (!o) {
          setCamera(false)
          setResult(null)
        }
        onOpenChange(o)
      }}
    >
      <SheetContent side="bottom" className="mx-auto max-h-[90dvh] max-w-md overflow-auto rounded-t-2xl px-4 pb-6">
        <SheetHeader className="px-0">
          <SheetTitle className="flex items-center gap-2">
            <BarcodeIcon className="size-5" /> {t("scan.title")} · RO {job.ro_number}
          </SheetTitle>
          <SheetDescription className="sr-only">{t("scan.cameraHint")}</SheetDescription>
        </SheetHeader>

        {result && (
          <div className={cn("flex items-start gap-2.5 rounded-lg border px-3 py-2.5 text-sm", tone.cls)} role="status" aria-live="polite">
            {tone.icon}
            <span>{message(result, t)}</span>
          </div>
        )}

        {cam.supported && (
          <div className="space-y-2">
            {camera ? (
              <div className="relative overflow-hidden rounded-lg bg-black">
                <video ref={cam.video} className="aspect-[4/3] w-full object-cover" playsInline muted />
                <div className="pointer-events-none absolute inset-x-8 top-1/2 h-0.5 -translate-y-1/2 bg-ai-2/80" aria-hidden="true" />
                <p className="absolute inset-x-0 bottom-0 bg-black/50 px-3 py-1.5 text-center text-xs text-white">{t("scan.cameraHint")}</p>
              </div>
            ) : null}
            <Button variant={camera ? "outline" : "default"} className="h-11 w-full" onClick={() => setCamera((c) => !c)}>
              <CameraIcon /> {camera ? t("scan.cameraOff") : t("scan.camera")}
            </Button>
          </div>
        )}

        <form
          className="space-y-1.5"
          onSubmit={(e) => {
            e.preventDefault()
            check(code)
          }}
        >
          <label htmlFor="scan-code" className="text-xs text-fg-3">
            {t("scan.type")}
          </label>
          <div className="flex gap-2">
            <Input
              id="scan-code"
              value={code}
              onChange={(e) => setCode(e.target.value.toUpperCase())}
              placeholder="04465-06135"
              autoCapitalize="characters"
              autoComplete="off"
              className="h-11 font-mono"
            />
            <Button type="submit" className="h-11" disabled={!code.trim() || scan.isPending}>
              {t("scan.check")}
            </Button>
          </div>
        </form>

        <div>
          <p className="mb-1.5 text-xs text-fg-3">{t("scan.demo")}</p>
          <div className="flex flex-wrap gap-1.5">
            {parts.map((p) => (
              <button
                key={p.part_no}
                type="button"
                onClick={() => check(p.part_no)}
                className="rounded-full border border-border-strong px-2.5 py-1 font-mono text-xs text-fg-2 hover:border-brand/60 hover:text-foreground"
                title={p.description}
              >
                {p.part_no}
              </button>
            ))}
            <button
              type="button"
              onClick={() => check(wrong)}
              className="rounded-full border border-dashed border-danger/50 px-2.5 py-1 text-xs text-danger hover:bg-danger-soft"
            >
              {t("scan.wrongDemo")}
            </button>
          </div>
        </div>
      </SheetContent>
    </Sheet>
  )
}
