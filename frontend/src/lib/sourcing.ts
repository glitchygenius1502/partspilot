/** Sourcing, transfers and network lookups. */
import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query"

import { api } from "@/lib/api/client"
import type { ExecuteOut, NetworkAvailability, PurchaseOrder, SourcingResult, TransferBook, TransferRequest, WsDelta } from "@/lib/api/types"
import { useSession } from "@/lib/session"
import { shopKeys } from "@/lib/shop"

export const sourcingKeys = {
  sources: (sid: string | null, roId: string) => ["sources", sid, roId] as const,
  transfers: (sid: string | null, store: string) => ["transfers", sid, store] as const,
  orders: (sid: string | null, store: string) => ["orders", sid, store] as const,
  network: (sid: string | null, part: string, store: string) => ["network", sid, part, store] as const,
}

export function useSources(roId: string | null, enabled: boolean) {
  const sid = useSession((s) => s.sessionId)
  return useQuery({
    queryKey: sourcingKeys.sources(sid, roId ?? ""),
    queryFn: () => api.get<SourcingResult[]>(`/api/ros/${roId}/sources`),
    enabled: !!sid && !!roId && enabled,
  })
}

export function useExecuteSource(roId: string) {
  const qc = useQueryClient()
  const sid = useSession((s) => s.sessionId)
  return useMutation({
    mutationFn: (body: { line_id: string; part_no: string; option_id: string }) =>
      api.post<ExecuteOut>(`/api/ros/${roId}/sources/execute`, body),
    onSettled: () => {
      qc.invalidateQueries({ queryKey: sourcingKeys.sources(sid, roId) })
      qc.invalidateQueries({ queryKey: shopKeys.ro(sid, roId) })
    },
  })
}

export function useTransfers(storeId: string) {
  const sid = useSession((s) => s.sessionId)
  return useQuery({
    queryKey: sourcingKeys.transfers(sid, storeId),
    queryFn: () => api.get<TransferBook>(`/api/stores/${storeId}/transfers`),
    enabled: !!sid,
  })
}

export function useOrders(storeId: string) {
  const sid = useSession((s) => s.sessionId)
  return useQuery({
    queryKey: sourcingKeys.orders(sid, storeId),
    queryFn: () => api.get<PurchaseOrder[]>(`/api/stores/${storeId}/orders`),
    enabled: !!sid,
  })
}

export function useDecideTransfer() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, decision, note }: { id: string; decision: "approve" | "decline"; note?: string }) =>
      api.post<TransferRequest>(`/api/transfers/${id}/decision`, { decision, note: note ?? "" }),
    onSettled: () => qc.invalidateQueries({ queryKey: ["transfers"] }),
  })
}

export function useNetworkPart(partNo: string | null, storeId: string) {
  const sid = useSession((s) => s.sessionId)
  return useQuery({
    queryKey: sourcingKeys.network(sid, partNo ?? "", storeId),
    queryFn: () => api.get<NetworkAvailability[]>(`/api/network/parts/${encodeURIComponent(partNo!)}?for_store=${storeId}`),
    enabled: !!sid && !!partNo,
    retry: false,
  })
}

/** Live transfer updates: patch every cached transfer book and refresh the affected views. */
export function applyTransferDelta(qc: QueryClient, sid: string | null, delta: WsDelta) {
  if (delta.transfers.length === 0) return
  for (const x of delta.transfers) {
    for (const store of [x.from_store, x.to_store]) {
      qc.setQueryData<TransferBook>(sourcingKeys.transfers(sid, store), (book) => {
        if (!book) return book
        const upsert = (list: TransferRequest[]) => {
          const i = list.findIndex((t) => t.id === x.id)
          return i === -1 ? [x, ...list] : list.map((t) => (t.id === x.id ? x : t))
        }
        return x.from_store === store ? { ...book, supplying: upsert(book.supplying) } : { ...book, receiving: upsert(book.receiving) }
      })
    }
    qc.invalidateQueries({ queryKey: shopKeys.ro(sid, x.ro_id) })
    qc.invalidateQueries({ queryKey: sourcingKeys.sources(sid, x.ro_id) })
  }
  qc.invalidateQueries({ queryKey: ["network"] })
}
