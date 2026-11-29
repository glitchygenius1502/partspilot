/** Governance: the action inbox, autonomy policy, audit log, notifications, customer texts, counts. */
import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query"

import { api } from "@/lib/api/client"
import type {
  Action,
  Role,
  AuditPage,
  CustomerMessage,
  DispatchRules,
  Notification,
  PolicyRule,
  PolicyView,
  AutonomyTier,
  ShelfCheck,
  TamperOut,
  WsDelta,
} from "@/lib/api/types"
import { useSession } from "@/lib/session"
import { shopKeys } from "@/lib/shop"
import { sourcingKeys } from "@/lib/sourcing"

export const govKeys = {
  actions: (sid: string | null, store: string) => ["actions", sid, store] as const,
  policy: (sid: string | null, store: string) => ["policy", sid, store] as const,
  audit: (sid: string | null, store: string | null) => ["audit", sid, store] as const,
  notifications: (sid: string | null, store: string) => ["notifications", sid, store] as const,
  checks: (sid: string | null, store: string) => ["shelf-checks", sid, store] as const,
}

const STAFF = new Set(["service_manager", "advisor", "parts_manager"])

const DECIDERS: Record<Action["type"], Role[]> = {
  transfer_request: ["service_manager", "advisor", "parts_manager"],
  vendor_po: ["service_manager", "advisor", "parts_manager"],
  schedule_commit: ["service_manager", "advisor"],
  customer_msg: ["service_manager", "advisor"],
  verify_pick: ["service_manager", "parts_manager"],
}

export function useCanDecide() {
  const persona = useSession((s) => s.persona)
  return (a: Action) => !!persona && persona.store_id === a.store_id && DECIDERS[a.type].includes(persona.role)
}


/** Inbox, notifications and counts belong to the persona's own store. */
export function useOwnStore() {
  const persona = useSession((s) => s.persona)
  const staff = !!persona && STAFF.has(persona.role)
  return { storeId: persona?.store_id ?? "downtown", staff, persona }
}

export function useActions(storeId: string, enabled = true) {
  const sid = useSession((s) => s.sessionId)
  return useQuery({
    queryKey: govKeys.actions(sid, storeId),
    queryFn: () => api.get<Action[]>(`/api/stores/${storeId}/actions?limit=200`),
    enabled: !!sid && enabled,
  })
}

function useInvalidateAfterAction() {
  const qc = useQueryClient()
  const sid = useSession((s) => s.sessionId)
  return (a: Action | undefined) => {
    qc.invalidateQueries({ queryKey: ["actions", sid] })
    qc.invalidateQueries({ queryKey: ["audit", sid] })
    qc.invalidateQueries({ queryKey: ["transfers", sid] })
    qc.invalidateQueries({ queryKey: ["orders", sid] })
    qc.invalidateQueries({ queryKey: ["notifications", sid] })
    qc.invalidateQueries({ queryKey: ["board", sid] }) // an undone plan puts jobs back
    if (a?.ro_id) {
      qc.invalidateQueries({ queryKey: shopKeys.ro(sid, a.ro_id) })
      qc.invalidateQueries({ queryKey: sourcingKeys.sources(sid, a.ro_id) })
    }
  }
}

export function useDecideAction() {
  const refresh = useInvalidateAfterAction()
  return useMutation({
    mutationFn: ({ action, decision, note, body }: { action: Action; decision: "approve" | "reject"; note?: string; body?: string }) =>
      api.post<Action>(`/api/actions/${action.id}/decision`, { decision, note: note ?? "", body: body ?? null }),
    onSettled: (data, _e, vars) => refresh(data ?? vars.action),
  })
}

export function useUndoAction() {
  const refresh = useInvalidateAfterAction()
  return useMutation({
    mutationFn: (action: Action) => api.post<Action>(`/api/actions/${action.id}/undo`),
    onSettled: (data, _e, action) => refresh(data ?? action),
  })
}

export function usePolicy(storeId: string) {
  const sid = useSession((s) => s.sessionId)
  return useQuery({
    queryKey: govKeys.policy(sid, storeId),
    queryFn: () => api.get<PolicyView>(`/api/stores/${storeId}/policy`),
    enabled: !!sid,
  })
}

export function useSavePolicy(storeId: string) {
  const qc = useQueryClient()
  const sid = useSession((s) => s.sessionId)
  return useMutation({
    mutationFn: (body: { tier: AutonomyTier; rules: PolicyRule[]; dispatch?: DispatchRules }) =>
      api.put<PolicyView>(`/api/stores/${storeId}/policy`, body),
    onSuccess: (view) => {
      qc.setQueryData(govKeys.policy(sid, storeId), view)
      qc.invalidateQueries({ queryKey: ["audit", sid] })
    },
  })
}

export function useAudit(storeId: string | null) {
  const sid = useSession((s) => s.sessionId)
  return useQuery({
    queryKey: govKeys.audit(sid, storeId),
    queryFn: () => api.get<AuditPage>(`/api/audit?limit=500${storeId ? `&store_id=${storeId}` : ""}`),
    enabled: !!sid,
  })
}

export function useTamper() {
  const qc = useQueryClient()
  const sid = useSession((s) => s.sessionId)
  return useMutation({
    mutationFn: (seq: number) => api.post<TamperOut>(`/api/audit/${seq}/tamper`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["audit", sid] }),
  })
}

export function useNotifications(storeId: string, enabled: boolean) {
  const sid = useSession((s) => s.sessionId)
  return useQuery({
    queryKey: govKeys.notifications(sid, storeId),
    queryFn: () => api.get<Notification[]>(`/api/stores/${storeId}/notifications?limit=60`),
    enabled: !!sid && enabled,
  })
}

export function useMarkRead(storeId: string) {
  const qc = useQueryClient()
  const sid = useSession((s) => s.sessionId)
  return useMutation({
    mutationFn: (body: { ids?: string[]; all?: boolean }) =>
      api.post<number>(`/api/stores/${storeId}/notifications/read`, { ids: body.ids ?? [], all: !!body.all }),
    onMutate: (body) => {
      qc.setQueryData<Notification[]>(govKeys.notifications(sid, storeId), (list) =>
        list?.map((n) => (body.all || body.ids?.includes(n.id) ? { ...n, read: true } : n))
      )
    },
  })
}

export function useReply(roId: string) {
  const qc = useQueryClient()
  const sid = useSession((s) => s.sessionId)
  return useMutation({
    mutationFn: ({ message, option }: { message: CustomerMessage; option: number }) =>
      api.post<CustomerMessage>(`/api/messages/${message.id}/reply`, { option }),
    onSettled: () => {
      qc.invalidateQueries({ queryKey: shopKeys.ro(sid, roId) })
      qc.invalidateQueries({ queryKey: ["audit", sid] })
    },
  })
}

export function useRecordAuthorization(roId: string) {
  const qc = useQueryClient()
  const sid = useSession((s) => s.sessionId)
  return useMutation({
    mutationFn: ({ lineId, approved, how }: { lineId: string; approved: boolean; how: "by phone" | "in person" }) =>
      api.post(`/api/ros/${roId}/lines/${lineId}/authorization`, { approved, how }),
    onSettled: () => {
      qc.invalidateQueries({ queryKey: shopKeys.ro(sid, roId) })
      qc.invalidateQueries({ queryKey: ["actions", sid] })
    },
  })
}

export function useShelfChecks(storeId: string, enabled = true) {
  const sid = useSession((s) => s.sessionId)
  return useQuery({
    queryKey: govKeys.checks(sid, storeId),
    queryFn: () => api.get<ShelfCheck[]>(`/api/stores/${storeId}/shelf-checks`),
    enabled: !!sid && enabled,
  })
}

export function useCount() {
  const qc = useQueryClient()
  const sid = useSession((s) => s.sessionId)
  return useMutation({
    mutationFn: ({ check, found }: { check: ShelfCheck; found: number }) =>
      api.post<ShelfCheck>(`/api/shelf-checks/${check.id}/count`, { found }),
    onSettled: (_d, _e, { check }) => {
      qc.invalidateQueries({ queryKey: govKeys.checks(sid, check.store_id) })
      if (check.ro_id) qc.invalidateQueries({ queryKey: shopKeys.ro(sid, check.ro_id) })
    },
  })
}

function upsert<T extends { id: string }>(list: T[] | undefined, items: T[], first = true): T[] | undefined {
  if (!list) return list
  const byId = new Map(items.map((i) => [i.id, i]))
  const kept = list.map((x) => byId.get(x.id) ?? x)
  const fresh = items.filter((i) => !list.some((x) => x.id === i.id))
  return first ? [...fresh, ...kept] : [...kept, ...fresh]
}

/** Merge governance changes from a live delta: inbox, notifications, counts, audit. */
export function applyGovernanceDelta(qc: QueryClient, sid: string | null, delta: WsDelta) {
  const stores = new Set<string>([
    ...delta.actions.map((a) => a.store_id),
    ...delta.notifications.map((n) => n.store_id),
    ...delta.shelf_checks.map((c) => c.store_id),
  ])
  for (const store of stores) {
    const actions = delta.actions.filter((a) => a.store_id === store)
    if (actions.length) qc.setQueryData<Action[]>(govKeys.actions(sid, store), (l) => upsert(l, actions))
    const notes = delta.notifications.filter((n) => n.store_id === store)
    if (notes.length) qc.setQueryData<Notification[]>(govKeys.notifications(sid, store), (l) => upsert(l, notes))
    if (delta.shelf_checks.some((c) => c.store_id === store)) qc.invalidateQueries({ queryKey: govKeys.checks(sid, store) })
  }
  for (const p of delta.policies) qc.invalidateQueries({ queryKey: govKeys.policy(sid, p.store_id) })
  if (delta.inbound.length || delta.actions.some((a) => a.type === "vendor_po"))
    qc.invalidateQueries({ queryKey: ["orders", sid] })
  for (const m of delta.messages) qc.invalidateQueries({ queryKey: shopKeys.ro(sid, m.ro_id) })
  for (const a of delta.actions) if (a.ro_id) qc.invalidateQueries({ queryKey: shopKeys.ro(sid, a.ro_id) })
  if (delta.audit_seq) qc.invalidateQueries({ queryKey: ["audit", sid] })
}
