import {
  ArrowRightIcon,
  CheckCircleIcon,
  CopyIcon,
  DotsThreeIcon,
  PackageIcon,
  PlusIcon,
  TrashIcon,
  TruckIcon,
  WarningIcon,
  WrenchIcon,
} from "@phosphor-icons/react"
import type { ReactNode } from "react"
import { Link } from "react-router"
import { toast } from "sonner"

import { AiAttribution, AiMark } from "@/components/brand/AiMark"
import { LogoMark, Wordmark } from "@/components/brand/Logo"
import { StatusDot } from "@/components/common/StatusDot"
import { AlignmentIcon, EvBayIcon, ExpressIcon, LiftIcon } from "@/components/domain/BayTypeIcon"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Input } from "@/components/ui/input"
import { Kbd } from "@/components/ui/kbd"
import { Label } from "@/components/ui/label"
import { Progress } from "@/components/ui/progress"
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Skeleton } from "@/components/ui/skeleton"
import { Switch } from "@/components/ui/switch"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { cn } from "@/lib/utils"

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="border-b border-border px-6 py-6 last:border-b-0">
      <h3 className="mb-4 text-2xs font-medium tracking-wide text-fg-3 uppercase">{title}</h3>
      {children}
    </section>
  )
}

const SWATCHES: { name: string; v: string; note?: string }[] = [
  { name: "background", v: "--background" },
  { name: "surface", v: "--surface" },
  { name: "surface-2", v: "--surface-2" },
  { name: "surface-3", v: "--surface-3" },
  { name: "border", v: "--border" },
  { name: "brand", v: "--brand", note: "Tekion teal" },
  { name: "brand-ink", v: "--brand-ink", note: "text on surface" },
  { name: "ok", v: "--ok" },
  { name: "warn", v: "--warn" },
  { name: "danger", v: "--danger" },
  { name: "info", v: "--info" },
]

const PARTS = [
  { no: "04465-0R020", desc: "Front brake pad set", store: "Northgate", qty: 2, eta: "10:30 AM", conf: 0.94 },
  { no: "16100-39466", desc: "Water pump assembly", store: "Westside", qty: 1, eta: "11:40 AM", conf: 0.88 },
  { no: "90915-YZZD4", desc: "Oil filter", store: "Downtown", qty: 14, eta: "On shelf", conf: 0.99 },
]

function Gallery() {
  return (
    <div className="bg-background text-foreground">
      <Section title="Brand">
        <div className="flex flex-wrap items-center gap-6">
          <Wordmark className="text-xl" />
          <LogoMark className="size-9" />
          <span className="flex items-center gap-2 text-sm text-fg-2">
            <AiMark className="size-5" /> agent mark
          </span>
          <AiAttribution>Proposed by PartsPilot</AiAttribution>
          <span className="text-ai text-sm font-semibold">AI gradient text</span>
        </div>
      </Section>

      <Section title="Color tokens">
        <div className="grid grid-cols-4 gap-2 sm:grid-cols-6">
          {SWATCHES.map((s) => (
            <div key={s.name} className="overflow-hidden rounded-md border border-border bg-surface">
              <div className="h-10" style={{ background: `var(${s.v})` }} />
              <div className="px-2 py-1.5">
                <div className="truncate font-mono text-2xs text-foreground">{s.name}</div>
                {s.note && <div className="truncate text-2xs text-fg-3">{s.note}</div>}
              </div>
            </div>
          ))}
          <div className="col-span-2 overflow-hidden rounded-md border border-border bg-surface">
            <div className="bg-ai h-10" />
            <div className="px-2 py-1.5">
              <div className="font-mono text-2xs text-foreground">ai gradient</div>
              <div className="text-2xs text-fg-3">agent presence only</div>
            </div>
          </div>
        </div>
      </Section>

      <Section title="Type">
        <div className="space-y-2">
          <div className="text-[2rem] leading-tight font-semibold tracking-[-0.025em]">Keep every bay earning.</div>
          <div className="text-xl font-semibold tracking-[-0.01em]">Control Tower · Downtown</div>
          <div className="text-base text-fg-2">
            Body 14 / 22. Pads for RO <span className="font-mono">#4471</span> are reserved by an earlier job.
          </div>
          <div className="text-sm text-fg-3">Secondary 13 / 20 · Tertiary metadata and captions.</div>
          <div className="flex items-baseline gap-4 font-mono text-sm tabular">
            <span>11:15 AM</span>
            <span>RO-4460</span>
            <span>04465-0R020</span>
            <span className="text-ok">+₹1,240</span>
            <span className="text-danger">−2.5 h</span>
          </div>
        </div>
      </Section>

      <Section title="Buttons">
        <div className="flex flex-wrap items-center gap-2">
          <Button>Approve plan</Button>
          <Button variant="outline">Modify</Button>
          <Button variant="secondary">Explain</Button>
          <Button variant="ghost">Dismiss</Button>
          <Button variant="destructive">
            <TrashIcon /> Reject
          </Button>
          <Button variant="link">View trace</Button>
          <Button disabled>Disabled</Button>
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <Button size="lg">
            Approve transfer <ArrowRightIcon data-icon="inline-end" />
          </Button>
          <Button size="sm" variant="outline">
            <PlusIcon data-icon="inline-start" /> Add line
          </Button>
          <Button size="xs" variant="secondary">
            Compact
          </Button>
          <Button size="icon-sm" variant="ghost" aria-label="Copy">
            <CopyIcon />
          </Button>
          <Button variant="outline" size="sm" className="gap-2">
            <AiMark className="size-3.5" /> Ask PartsPilot
          </Button>
        </div>
      </Section>

      <Section title="Status and risk">
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant="ok">
            <CheckCircleIcon weight="fill" /> Ready
          </Badge>
          <Badge variant="warn">
            <WarningIcon weight="fill" /> At risk
          </Badge>
          <Badge variant="danger">
            <WarningIcon weight="fill" /> Waiting on parts
          </Badge>
          <Badge variant="info">Inbound 10:30</Badge>
          <Badge variant="brand">Network</Badge>
          <Badge>Customer pay</Badge>
          <Badge variant="outline">Warranty</Badge>
          <Badge variant="ai">
            <AiMark className="size-3" /> Auto-approved
          </Badge>
        </div>
        <div className="mt-4 flex items-center gap-5 text-sm text-fg-2">
          <span className="flex items-center gap-2">
            <StatusDot tone="ok" pulse /> Live
          </span>
          <span className="flex items-center gap-2">
            <StatusDot tone="warn" /> Reconnecting
          </span>
          <span className="flex items-center gap-2">
            <StatusDot tone="danger" /> Idle bay
          </span>
          <span className="flex items-center gap-2">
            <StatusDot tone="neutral" /> Closed
          </span>
        </div>
      </Section>

      <Section title="Domain icons">
        <div className="flex flex-wrap items-center gap-5 text-fg-2">
          {[
            [LiftIcon, "General lift"],
            [ExpressIcon, "Express lane"],
            [AlignmentIcon, "Alignment"],
            [EvBayIcon, "EV / HV bay"],
          ].map(([Cmp, label]) => {
            const I = Cmp as typeof LiftIcon
            return (
              <span key={label as string} className="flex items-center gap-2 text-sm">
                <I className="size-5" /> {label as string}
              </span>
            )
          })}
          <span className="flex items-center gap-2 text-sm">
            <PackageIcon className="size-5" /> Part
          </span>
          <span className="flex items-center gap-2 text-sm">
            <TruckIcon className="size-5" /> Transfer
          </span>
          <span className="flex items-center gap-2 text-sm">
            <WrenchIcon className="size-5" /> Technician
          </span>
        </div>
      </Section>

      <Section title="Inputs">
        <div className="grid max-w-xl gap-4 sm:grid-cols-2">
          <div className="space-y-1.5">
            <Label htmlFor="lab-ro">RO number</Label>
            <Input id="lab-ro" placeholder="e.g. 4460" className="font-mono" />
          </div>
          <div className="space-y-1.5">
            <Label>Store</Label>
            <Select defaultValue="northgate">
              <SelectTrigger className="w-full">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="downtown">Downtown</SelectItem>
                <SelectItem value="northgate">Northgate</SelectItem>
                <SelectItem value="westside">Westside</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="lab-err">Auto-approve limit</Label>
            <Input id="lab-err" aria-invalid defaultValue="-20" className="font-mono" />
            <p className="text-xs text-danger">Must be a positive amount in rupees.</p>
          </div>
          <div className="flex flex-col justify-end gap-3">
            <label className="flex items-center gap-2 text-sm">
              <Switch defaultChecked /> Spoken alerts
            </label>
            <label className="flex items-center gap-2 text-sm">
              <Checkbox defaultChecked /> Warranty ROs use OEM only
            </label>
          </div>
        </div>
        <RadioGroup defaultValue="advise" className="mt-5 flex gap-5">
          {["advise", "assist", "auto"].map((v) => (
            <label key={v} className="flex items-center gap-2 text-sm capitalize">
              <RadioGroupItem value={v} /> {v}
            </label>
          ))}
        </RadioGroup>
      </Section>

      <Section title="Navigation and overlays">
        <div className="flex flex-wrap items-center gap-3">
          <Tabs defaultValue="today">
            <TabsList>
              <TabsTrigger value="today">Today</TabsTrigger>
              <TabsTrigger value="mc">100-day Monte Carlo</TabsTrigger>
            </TabsList>
          </Tabs>
          <ToggleGroup type="single" defaultValue="15" variant="outline" size="sm">
            <ToggleGroupItem value="15">15m</ToggleGroupItem>
            <ToggleGroupItem value="60">1h</ToggleGroupItem>
            <ToggleGroupItem value="day">Day</ToggleGroupItem>
          </ToggleGroup>
          <Tooltip>
            <TooltipTrigger asChild>
              <Button variant="outline" size="sm">
                Hover me
              </Button>
            </TooltipTrigger>
            <TooltipContent>
              Vendor P80 ETA <span className="font-mono">2:20 PM</span>
            </TooltipContent>
          </Tooltip>
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button variant="ghost" size="icon-sm" aria-label="More">
                <DotsThreeIcon weight="bold" />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent>
              <DropdownMenuItem>Explain risk</DropdownMenuItem>
              <DropdownMenuItem>What if we wait?</DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuItem variant="destructive">Cancel transfer</DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
          <Button variant="outline" size="sm" onClick={() => toast.success("Transfer requested", { description: "Northgate · 1 × 04465-0R020 · ready 10:30 AM" })}>
            Show toast
          </Button>
          <span className="flex items-center gap-1 text-sm text-fg-3">
            <Kbd>⌘</Kbd>
            <Kbd>K</Kbd> command menu
          </span>
        </div>
      </Section>

      <Section title="Dense table">
        <div className="overflow-hidden rounded-md border border-border bg-surface">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Part</TableHead>
                <TableHead>Source</TableHead>
                <TableHead className="text-right">Qty</TableHead>
                <TableHead>Ready</TableHead>
                <TableHead className="text-right">Confidence</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {PARTS.map((p) => (
                <TableRow key={p.no}>
                  <TableCell>
                    <div className="font-mono text-xs">{p.no}</div>
                    <div className="text-xs text-fg-3">{p.desc}</div>
                  </TableCell>
                  <TableCell>{p.store}</TableCell>
                  <TableCell className="text-right font-mono tabular">{p.qty}</TableCell>
                  <TableCell className="font-mono text-xs tabular">{p.eta}</TableCell>
                  <TableCell className="text-right">
                    <div className="ml-auto flex w-24 items-center gap-2">
                      <Progress value={p.conf * 100} className="h-1" />
                      <span className="font-mono text-xs tabular">{Math.round(p.conf * 100)}%</span>
                    </div>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      </Section>

      <Section title="Panels and loading">
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="corner-plus rounded-lg border border-border bg-surface p-4">
            <div className="text-sm font-medium">Hero panel</div>
            <p className="mt-1 text-sm text-fg-3">Corner-plus accents. Landing page and scenario card only.</p>
          </div>
          <div className="ring-ai rounded-lg p-4">
            <div className="flex items-center gap-2 text-sm font-medium">
              <AiMark /> Proposed plan
            </div>
            <p className="mt-1 text-sm text-fg-3">Gradient hairline marks the agent's own proposals.</p>
          </div>
          <div className="space-y-2 rounded-lg border border-border bg-surface p-4">
            <Skeleton className="h-3.5 w-1/3" />
            <Skeleton className="h-3 w-3/4" />
            <Skeleton className="h-3 w-2/3" />
          </div>
          <div className="rounded-lg border border-border bg-surface p-4 shadow-float">
            <div className="text-sm font-medium">Floating layer</div>
            <p className="mt-1 text-sm text-fg-3">Shadows only for things that float.</p>
          </div>
        </div>
      </Section>
    </div>
  )
}

export function LabPage() {
  return (
    <div className="min-h-dvh bg-background">
      <header className="sticky top-0 z-30 flex h-12 items-center gap-3 border-b border-border bg-surface/95 px-5 backdrop-blur">
        <Link to="/app/control-tower" className="rounded-md">
          <Wordmark />
        </Link>
        <span className="text-fg-4">/</span>
        <span className="text-sm font-medium">Design lab</span>
        <span className="ml-auto text-xs text-fg-3">Every primitive, both themes, side by side</span>
      </header>
      <div className="grid lg:grid-cols-2">
        {(["light", "dark"] as const).map((theme) => (
          <div key={theme} className={cn(theme, "border-border lg:border-r last:border-r-0")}>
            <div className="sticky top-12 z-20 border-b border-border bg-surface/95 px-6 py-2 text-xs font-medium text-fg-3 backdrop-blur">
              {theme === "light" ? "Light" : "Dark"}
            </div>
            <Gallery />
          </div>
        ))}
      </div>
    </div>
  )
}
