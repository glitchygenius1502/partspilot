import {
  CalendarCheckIcon,
  CaretDownIcon,
  CaretUpIcon,
  CheckIcon,
  EyeIcon,
  FlaskIcon,
  HandPointingIcon,
  LightningIcon,
  LockSimpleIcon,
  MinusIcon,
  PlusIcon,
  ShieldCheckIcon,
  TrashIcon,
  XIcon,
} from "@phosphor-icons/react"
import { useEffect, useMemo, useRef, useState } from "react"
import { toast } from "sonner"

import { AiMark } from "@/components/brand/AiMark"
import { PAGE_BODY } from "@/components/common/page"
import { PageHeader } from "@/components/common/PageHeader"
import { QueryError } from "@/components/common/QueryError"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Skeleton } from "@/components/ui/skeleton"
import { Switch } from "@/components/ui/switch"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { ACTION_TYPE, MODE_LABEL, TIER_LABEL } from "@/features/governance/labels"
import { api, ApiError } from "@/lib/api/client"
import type { ActionType, AutonomyTier, DispatchRules, PolicyDecision, PolicyMode, PolicyRule } from "@/lib/api/types"
import { usePolicy, useSavePolicy } from "@/lib/governance"
import { useStores } from "@/lib/queries"
import { fmtClock } from "@/lib/time"
import { useViewStoreId } from "@/lib/ui"
import { cn } from "@/lib/utils"

const TIER_CAN: Record<AutonomyTier, [string, boolean | "some"][]> = {
  advise: [["Flags risks and explains why", true], ["Drafts transfers, orders and texts", false], ["Runs actions on its own", false]],
  assist: [["Flags risks and explains why", true], ["Drafts transfers, orders and texts", true], ["Runs actions on its own", "some"]],
  auto: [["Flags risks and explains why", true], ["Drafts transfers, orders and texts", true], ["Runs actions on its own", true]],
}
const TIER_SOME: Record<AutonomyTier, string> = { advise: "", assist: "Shelf counts only", auto: "Within your rules" }
const TYPES = Object.keys(ACTION_TYPE) as ActionType[]
const MODES: PolicyMode[] = ["auto", "approve", "block"]

/** Edits as text (so "12." and "0.5" survive typing) and commits a number only when it's valid. */
function NumberField({
  value,
  onChange,
  prefix,
  suffix,
  label,
  disabled,
  integer = false,
}: {
  value: number | null
  onChange: (v: number | null) => void
  prefix?: string
  suffix?: string
  label: string
  disabled: boolean
  integer?: boolean
}) {
  const [text, setText] = useState<string | null>(null) // non-null while the person is typing
  const shown = text ?? (value == null ? "" : String(value))
  const commit = (raw: string) => {
    if (raw === "") return onChange(null)
    const n = Number(raw)
    if (Number.isFinite(n)) onChange(Math.min(100_000, integer ? Math.round(n) : Math.round(n * 100) / 100))
  }
  return (
    <label className="flex items-center gap-1 rounded-md border border-border bg-background pr-2 pl-2 focus-within:ring-2 focus-within:ring-ring">
      <span className="sr-only">{label}</span>
      {prefix && <span className="text-2xs text-fg-3" aria-hidden="true">{prefix}</span>}
      <input
        inputMode={integer ? "numeric" : "decimal"}
        disabled={disabled}
        value={shown}
        placeholder="any"
        onChange={(e) => {
          const cleaned = e.target.value.replace(integer ? /[^\d]/g : /[^\d.]/g, "")
          const [whole, ...rest] = cleaned.split(".")
          const next = rest.length ? `${whole}.${rest.join("").slice(0, 2)}` : (whole ?? "")
          setText(next)
          if (next === "" || /^\d+(\.\d{1,2})?$/.test(next)) commit(next)
        }}
        onBlur={() => {
          if (text != null && text !== ".") commit(text.replace(/\.$/, ""))
          setText(null)
        }}
        className="h-7 w-14 bg-transparent font-mono text-xs tabular outline-none placeholder:text-fg-4 disabled:opacity-60"
      />
      {suffix && <span className="text-2xs text-fg-3" aria-hidden="true">{suffix}</span>}
    </label>
  )
}

function RuleRow({ rule, index, editable, onChange, onRemove, onMove, last }: { rule: PolicyRule; index: number; editable: boolean; onChange: (r: PolicyRule) => void; onRemove: () => void; onMove: (d: -1 | 1) => void; last: boolean }) {
  const meta = ACTION_TYPE[rule.action_type]
  const Icon = meta.icon
  const set = <K extends keyof PolicyRule>(k: K, v: PolicyRule[K]) => onChange({ ...rule, [k]: v })
  const showCost = rule.action_type === "transfer_request" || rule.action_type === "vendor_po"
  return (
    <li className="grid grid-cols-[28px_170px_150px_minmax(0,1fr)_auto] items-center gap-3 border-b border-border px-4 py-3 last:border-b-0">
      <span className="font-mono text-2xs text-fg-3 tabular">{index + 1}</span>
      <span className="flex items-center gap-2 text-sm text-foreground">
        <Icon className="size-4 text-fg-3" /> {meta.plural}
      </span>
      <Select value={rule.mode} onValueChange={(v) => set("mode", v as PolicyMode)} disabled={!editable}>
        <SelectTrigger size="sm" aria-label={`${meta.plural}: what PartsPilot may do`} className={cn("h-7 text-xs", rule.mode === "block" && "text-danger", rule.mode === "auto" && "text-brand-ink")}>
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {MODES.map((m) => (
            <SelectItem key={m} value={m} className="text-xs">
              {MODE_LABEL[m]}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <div className="flex flex-wrap items-center gap-2">
        {showCost && <NumberField label={`${meta.plural}: maximum landed cost in dollars`} prefix="≤ $" value={rule.max_cost} onChange={(v) => set("max_cost", v)} disabled={!editable} />}
        {rule.action_type === "transfer_request" && (
          <>
            <NumberField label={`${meta.plural}: maximum distance in miles`} prefix="≤" suffix="mi" value={rule.max_distance_mi} onChange={(v) => set("max_distance_mi", v)} disabled={!editable} />
            <label className="flex items-center gap-1.5 text-2xs text-fg-2">
              <Switch size="sm" checked={rule.group_only} onCheckedChange={(v) => set("group_only", v)} disabled={!editable} aria-label={`${meta.plural}: our group only`} />
              Our group only
            </label>
          </>
        )}
        {rule.action_type === "schedule_commit" && (
          <NumberField integer label={`${meta.plural}: maximum schedule changes`} prefix="≤" suffix="moves" value={rule.max_changes} onChange={(v) => set("max_changes", v)} disabled={!editable} />
        )}
        {!showCost && rule.action_type !== "schedule_commit" && <span className="text-2xs text-fg-3">No limits for this kind of action</span>}
      </div>
      <div className="flex items-center gap-0.5">
        {editable && (
          <>
            <Button size="icon-xs" variant="ghost" aria-label={`Move ${meta.plural} rule up`} disabled={index === 0} onClick={() => onMove(-1)}>
              <CaretUpIcon />
            </Button>
            <Button size="icon-xs" variant="ghost" aria-label={`Move ${meta.plural} rule down`} disabled={last} onClick={() => onMove(1)}>
              <CaretDownIcon />
            </Button>
            <Button size="icon-xs" variant="ghost" aria-label={`Remove ${meta.plural} rule`} onClick={onRemove}>
              <TrashIcon />
            </Button>
          </>
        )}
      </div>
    </li>
  )
}

function Trial({ storeId, tier, rules }: { storeId: string; tier: AutonomyTier; rules: PolicyRule[] }) {
  const [type, setType] = useState<ActionType>("transfer_request")
  const [cost, setCost] = useState<number | null>(95)
  const [miles, setMiles] = useState<number | null>(9)
  const [group, setGroup] = useState(true)
  const [changes, setChanges] = useState<number | null>(2)
  const [result, setResult] = useState<PolicyDecision | null>(null)
  const latest = useRef(0)
  useEffect(() => {
    const ask = ++latest.current
    const t = window.setTimeout(() => {
      api
        .post<PolicyDecision>(`/api/stores/${storeId}/policy/trial`, {
          policy: { tier, rules },
          action: { type, cost: cost ?? 0, distance_mi: miles, same_group: group, changes: changes ?? 0 },
        })
        .then((r) => ask === latest.current && setResult(r)) // ignore answers to older questions
        .catch(() => ask === latest.current && setResult(null))
    }, 180)
    return () => window.clearTimeout(t)
  }, [storeId, tier, rules, type, cost, miles, group, changes])
  const tone = result?.mode === "auto" ? "ok" : result?.mode === "block" ? "danger" : "warn"
  return (
    <section className="rounded-lg border border-border bg-surface">
      <header className="border-b border-border px-4 py-3">
        <div className="flex items-center gap-2">
          <FlaskIcon className="size-4 text-fg-3" />
          <h2 className="text-sm font-medium text-foreground">Try it</h2>
        </div>
        <p className="mt-0.5 text-xs text-fg-3">What would PartsPilot do with these settings? Nothing is saved or sent.</p>
      </header>
      <div className="flex flex-wrap items-center gap-2 px-4 py-3">
        <Select value={type} onValueChange={(v) => setType(v as ActionType)}>
          <SelectTrigger size="sm" className="h-7 w-44 text-xs" aria-label="Kind of action to try">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {TYPES.map((t) => (
              <SelectItem key={t} value={t} className="text-xs">
                A {ACTION_TYPE[t].label.toLowerCase()}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        {(type === "transfer_request" || type === "vendor_po") && <NumberField label="Trial action cost in dollars" prefix="$" value={cost} onChange={setCost} disabled={false} />}
        {type === "transfer_request" && (
          <>
            <NumberField label="Trial transfer distance in miles" suffix="mi" value={miles} onChange={setMiles} disabled={false} />
            <label className="flex items-center gap-1.5 text-2xs text-fg-2">
              <Switch size="sm" checked={group} onCheckedChange={setGroup} aria-label="Trial transfer from a store in our group" /> From a store in our group
            </label>
          </>
        )}
        {type === "schedule_commit" && <NumberField integer label="Trial re-plan changes" suffix="moves" value={changes} onChange={setChanges} disabled={false} />}
      </div>
      {result && (
        <div className={cn("mx-4 mb-4 flex items-start gap-2 rounded-md px-3 py-2 text-xs", tone === "ok" ? "bg-ok-soft" : tone === "danger" ? "bg-danger-soft" : "bg-warn-soft")}>
          {result.mode === "auto" ? <AiMark className="mt-px size-3.5" /> : result.mode === "block" ? <XIcon className="mt-px size-3.5 text-danger" /> : <ShieldCheckIcon className="mt-px size-3.5 text-warn" />}
          <span>
            <span className={cn("font-medium", tone === "ok" ? "text-ok" : tone === "danger" ? "text-danger" : "text-warn")}>{MODE_LABEL[result.mode]}.</span>{" "}
            <span className="text-fg-2">{result.reason}</span>
          </span>
        </div>
      )}
    </section>
  )
}

const DISPATCH_MODES: { id: DispatchRules["mode"]; label: string; hint: string }[] = [
  { id: "off", label: "Off", hint: "The schedule changes only when a person re-plans." },
  { id: "suggest", label: "Suggest", hint: "Every re-plan becomes a card for you to approve." },
  { id: "auto", label: "Auto", hint: "Internal moves within these limits run on their own; anything a customer would notice is a card." },
]
const QUIET = [0, 10, 15, 30, 60]

function DispatcherRules({ value, onChange, editable, tier }: { value: DispatchRules; onChange: (d: DispatchRules) => void; editable: boolean; tier: AutonomyTier }) {
  const set = (patch: Partial<DispatchRules>) => onChange({ ...value, ...patch })
  const mode = DISPATCH_MODES.find((m) => m.id === value.mode)
  const auto = value.mode === "auto"
  return (
    <section aria-labelledby="dispatch-h" className="rounded-lg border border-border bg-surface">
      <header className="flex items-start gap-3 border-b border-border px-4 py-3">
        <span className="ring-ai mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-md">
          <CalendarCheckIcon className="size-4 text-foreground" />
        </span>
        <div className="min-w-0">
          <h2 id="dispatch-h" className="text-sm font-medium text-foreground">
            Dispatcher agent
          </h2>
          <p className="mt-0.5 text-xs text-fg-3">
            Re-plans the day when something changes: walk-ins, no-shows, techs out, late parts, findings on the lift. Every move is explained and can be undone.
          </p>
        </div>
        {tier === "advise" && <Badge variant="info" className="ml-auto shrink-0">Off in Advise mode</Badge>}
      </header>
      <div className="grid gap-x-8 gap-y-4 px-4 py-4 md:grid-cols-2">
        <div className="space-y-1.5">
          <span id="dispatch-mode" className="text-xs font-medium text-foreground">
            Mode
          </span>
          <ToggleGroup
            type="single"
            variant="outline"
            aria-labelledby="dispatch-mode"
            value={value.mode}
            onValueChange={(v) => v && set({ mode: v as DispatchRules["mode"] })}
            disabled={!editable}
            className="w-full"
          >
            {DISPATCH_MODES.map((m) => (
              <ToggleGroupItem key={m.id} value={m.id} className="flex-1">
                {m.label}
              </ToggleGroupItem>
            ))}
          </ToggleGroup>
          <p className="text-2xs leading-snug text-fg-3">{mode?.hint}</p>
        </div>
        <div className={cn("space-y-3", !auto && "opacity-60")}>
          <div className="flex items-center justify-between gap-3">
            <span className="text-xs text-fg-2">Most jobs it may move on its own</span>
            <span className="flex items-center gap-1">
              <Button size="icon-xs" variant="outline" aria-label="Fewer" disabled={!editable || !auto || value.max_moves <= 1} onClick={() => set({ max_moves: value.max_moves - 1 })}>
                <MinusIcon />
              </Button>
              <span className="w-7 text-center font-mono text-sm text-foreground tabular" aria-live="polite">
                {value.max_moves}
              </span>
              <Button size="icon-xs" variant="outline" aria-label="More" disabled={!editable || !auto || value.max_moves >= 20} onClick={() => set({ max_moves: value.max_moves + 1 })}>
                <PlusIcon />
              </Button>
            </span>
          </div>
          <label className="flex items-center justify-between gap-3 text-xs text-fg-2">
            Never delay someone waiting in the lounge without asking
            <Switch checked={value.protect_waiters} disabled={!editable || !auto} onCheckedChange={(v) => set({ protect_waiters: v })} />
          </label>
          <div className="flex items-center justify-between gap-3 text-xs text-fg-2">
            <span>After a person changes the schedule, ask first for</span>
            <Select value={String(value.quiet_minutes)} onValueChange={(v) => set({ quiet_minutes: Number(v) })} disabled={!editable || !auto}>
              <SelectTrigger size="sm" className="h-7 w-24 text-xs" aria-label="Quiet period">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {QUIET.map((m) => (
                  <SelectItem key={m} value={String(m)} className="text-xs">
                    {m ? `${m} min` : "No pause"}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <p className="text-2xs text-fg-3">Backlog fills (recon, prep in idle bays) don't count as moves: nobody's plan changes.</p>
        </div>
      </div>
    </section>
  )
}

export function PoliciesPage() {
  const storeId = useViewStoreId()
  const { data: view, isLoading, isError, error, refetch } = usePolicy(storeId)
  const { data: stores } = useStores()
  const save = useSavePolicy(storeId)
  // Edits belong to one version of one store's policy; switching stores or a newer save drops them.
  const version = `${storeId}:${view?.policy.updated_at ?? -1}:${view?.policy.updated_by ?? ""}`
  type Draft = { version: string; tier: AutonomyTier | null; rules: PolicyRule[] | null; dispatch: DispatchRules | null }
  const empty: Draft = { version, tier: null, rules: null, dispatch: null }
  const [draft, setDraft] = useState<Draft>(empty)
  const mine = draft.version === version ? draft : empty
  const setTier = (tier: AutonomyTier | null) => setDraft({ ...mine, tier })
  const setRules = (rules: PolicyRule[] | null) => setDraft({ ...mine, rules })
  const setDispatch = (dispatch: DispatchRules) => setDraft({ ...mine, dispatch })
  const [adding, setAdding] = useState<ActionType>("vendor_po")
  const store = stores?.find((s) => s.id === storeId)
  const curTier = mine.tier ?? view?.policy.tier ?? "assist"
  const curRules = useMemo(() => mine.rules ?? view?.policy.rules ?? [], [mine.rules, view])
  const curDispatch = mine.dispatch ?? view?.policy.dispatch ?? { mode: "auto", max_moves: 4, protect_waiters: true, quiet_minutes: 15 }
  const dirty =
    !!view &&
    (curTier !== view.policy.tier ||
      JSON.stringify(curRules) !== JSON.stringify(view.policy.rules) ||
      JSON.stringify(curDispatch) !== JSON.stringify(view.policy.dispatch))
  const canEdit = !!view?.can_edit
  const editable = canEdit && !save.isPending // no edits while a save is in flight

  const update = (i: number, r: PolicyRule) => setRules(curRules.map((x, j) => (j === i ? r : x)))
  const remove = (i: number) => setRules(curRules.filter((_, j) => j !== i))
  const move = (i: number, d: -1 | 1) => {
    const next = [...curRules]
    const [r] = next.splice(i, 1)
    next.splice(i + d, 0, r!)
    setRules(next)
  }
  const add = () => {
    const base = view?.defaults.find((r) => r.action_type === adding)
    const id = `${adding.replace("_", "-")}-${Date.now().toString(36).slice(-4)}`
    setRules([
      ...curRules,
      base ? { ...base, id } : { id, action_type: adding, mode: "approve", max_cost: null, max_distance_mi: null, group_only: false, max_changes: null, note: "" },
    ])
  }
  const onSave = () =>
    save.mutate(
      { tier: curTier, rules: curRules, dispatch: curDispatch },
      {
        onSuccess: (v) => toast.success("Policy saved", { description: `${store?.short_name} is in ${TIER_LABEL[v.policy.tier]} mode. Logged to the audit trail.` }),
        onError: (e) => toast.error("Couldn't save", { description: e instanceof ApiError ? e.detail : undefined }),
      }
    )

  if (isError && !view) {
    return (
      <div className="flex h-full min-h-0 flex-col">
        <PageHeader title="Policies" />
        <QueryError what="this store's policy" error={error} onRetry={() => void refetch()} className="m-6" />
      </div>
    )
  }
  return (
    <div className="flex h-full min-h-0 flex-col">
      <PageHeader
        title="Policies"
        meta={
          view
            ? `${store?.short_name ?? storeId} · ${view.policy.updated_by === "default" ? "default settings" : `changed by ${view.policy.updated_by} at ${fmtClock(view.policy.updated_at)}`}`
            : undefined
        }
        actions={
          !canEdit && view ? (
            <Badge variant="outline">
              <LockSimpleIcon /> View only. Store managers can change this.
            </Badge>
          ) : undefined
        }
      />
      <div className="min-h-0 flex-1 overflow-auto">
        <div className={cn(PAGE_BODY, "grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_380px]")}>
          <div className="min-w-0 space-y-6">
            <section aria-labelledby="tier-h">
              <h2 id="tier-h" className="text-sm font-medium text-foreground">
                How much PartsPilot does on its own
              </h2>
              <p className="mt-1 text-sm text-fg-3">Every action is logged and explained, whatever the mode. Customer texts always wait for a person unless a rule allows them.</p>
              {isLoading ? (
                <div className="mt-4 grid grid-cols-3 gap-3">
                  {[0, 1, 2].map((i) => (
                    <Skeleton key={i} className="h-40" />
                  ))}
                </div>
              ) : (
                <div role="radiogroup" aria-label="Autonomy mode" className="mt-4 grid grid-cols-3 gap-3">
                  {view?.tiers.map((t) => {
                    const on = curTier === t.tier
                    return (
                      <button
                        key={t.tier}
                        type="button"
                        role="radio"
                        aria-checked={on}
                        disabled={!editable}
                        onClick={() => setTier(t.tier)}
                        className={cn(
                          "relative flex flex-col rounded-xl border bg-surface p-4 text-left transition-[border-color,box-shadow,transform] duration-200 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
                          on
                          ? "border-brand bg-[radial-gradient(120%_80%_at_0%_0%,color-mix(in_oklab,var(--brand)_12%,transparent),transparent_70%)] shadow-[inset_0_0_0_1px_var(--brand),0_14px_44px_-18px_var(--brand)]"
                          : "border-border enabled:hover:-translate-y-px enabled:hover:border-border-strong",
                          !editable && !on && "opacity-70"
                        )}
                      >
                        <span className="flex items-center gap-2">
                          <span className={cn("grid size-4 place-items-center rounded-full border", on ? "border-brand bg-brand" : "border-border-strong")}>
                            {on && <span className="size-1.5 rounded-full bg-background" />}
                          </span>
                          {(() => {
                          const TierIcon = t.tier === "advise" ? EyeIcon : t.tier === "assist" ? HandPointingIcon : LightningIcon
                          return <TierIcon weight="duotone" className={cn("size-4", on ? "text-brand-ink" : "text-fg-3")} aria-hidden="true" />
                        })()}
                        <span className="text-sm font-semibold text-foreground">{t.label}</span>
                          {view.policy.tier === t.tier && <span className="ml-auto text-2xs text-fg-3">current</span>}
                        </span>
                        <span className="mt-2 text-xs leading-relaxed text-fg-2">{t.summary}</span>
                        <ul className="mt-3 space-y-1 border-t border-border pt-3">
                          {TIER_CAN[t.tier].map(([label, yes]) => (
                            <li key={label} className="flex items-center gap-2 text-2xs text-fg-2">
                              {yes === true ? <CheckIcon className="size-3 text-ok" /> : yes === "some" ? <MinusIcon className="size-3 text-warn" /> : <XIcon className="size-3 text-fg-4" />}
                              <span className={cn(yes === false && "text-fg-4")}>
                                {label}
                                {yes === "some" && <span className="text-fg-3"> · {TIER_SOME[t.tier]}</span>}
                              </span>
                            </li>
                          ))}
                        </ul>
                      </button>
                    )
                  })}
                </div>
              )}
            </section>

            {view && <DispatcherRules value={curDispatch} onChange={setDispatch} editable={editable} tier={curTier} />}

            <section aria-labelledby="rules-h" className="rounded-lg border border-border bg-surface">
              <header className="flex items-center gap-3 border-b border-border px-4 py-3">
                <div>
                  <h2 id="rules-h" className="text-sm font-medium text-foreground">
                    Guardrails
                  </h2>
                  <p className="mt-0.5 text-xs text-fg-3">
                    Checked top to bottom; the first match decides. In Auto, matching actions run on their own. “Never” rules apply in every mode, even to people.
                  </p>
                </div>
                {curTier !== "auto" && <Badge variant="info" className="ml-auto shrink-0">Auto rules apply in Auto mode</Badge>}
              </header>
              <ul>
                {curRules.map((r, i) => (
                  <RuleRow key={r.id} rule={r} index={i} editable={editable} last={i === curRules.length - 1} onChange={(x) => update(i, x)} onRemove={() => remove(i)} onMove={(d) => move(i, d)} />
                ))}
                {curRules.length === 0 && <li className="px-4 py-6 text-center text-sm text-fg-3">No rules. Everything needs approval.</li>}
              </ul>
              {editable && (
                <div className="flex items-center gap-2 border-t border-border px-4 py-2.5">
                  <Select value={adding} onValueChange={(v) => setAdding(v as ActionType)}>
                    <SelectTrigger size="sm" className="h-7 w-40 text-xs" aria-label="Kind of action for the new rule">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {TYPES.map((t) => (
                        <SelectItem key={t} value={t} className="text-xs">
                          {ACTION_TYPE[t].plural}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  <Button size="xs" variant="outline" onClick={add}>
                    <PlusIcon /> Add rule
                  </Button>
                </div>
              )}
            </section>

          </div>
          {/* Beside the settings on wide screens, so the answer changes as you edit. */}
          <aside aria-label="Try these settings" className="xl:sticky xl:top-6">
            <Trial storeId={storeId} tier={curTier} rules={curRules} />
          </aside>
        </div>
      </div>
      {canEdit && dirty && (
        <div className="flex shrink-0 items-center gap-3 border-t border-border bg-surface px-6 py-3">
          <span className="text-sm text-fg-2">Unsaved changes</span>
          <span className="text-xs text-fg-3">Saving is logged with your name.</span>
          <Button
            size="sm"
            variant="ghost"
            className="ml-auto"
            onClick={() => setDraft(empty)}
          >
            Discard
          </Button>
          <Button size="sm" onClick={onSave} disabled={save.isPending}>
            {save.isPending ? "Saving…" : "Save policy"}
          </Button>
        </div>
      )}
    </div>
  )
}
