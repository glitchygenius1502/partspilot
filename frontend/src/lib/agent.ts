/** Ask PartsPilot: streamed agent turns, the transcript, status and briefings. */
import { useQuery } from "@tanstack/react-query"
import { create } from "zustand"

import { api, ApiError } from "@/lib/api/client"
import type { AgentCard, AgentEvent, AgentStatus, Briefing, ToolTrace, TurnRecord } from "@/lib/api/types"
import { useSession } from "@/lib/session"

export type Screen = "control_tower" | "parts_desk" | "impact" | "policies" | "audit" | "repair_order" | "tech" | "lot" | "other"

export interface RunningTool {
  id: string
  name: string
  label: string
  trace?: ToolTrace
}

export interface ChatTurn {
  id: string
  via: "text" | "voice"
  user: string
  reply: string
  tools: RunningTool[]
  cards: AgentCard[]
  status: "streaming" | "done" | "error"
  model: string | null
  offline: boolean
  ms: number
  notice: string
}

interface AgentState {
  open: boolean
  turns: ChatTurn[]
  busy: boolean
  traceFor: string | null
  planToOpen: string | null
  controller: AbortController | null
  setOpen: (open: boolean) => void
  toggle: () => void
  reset: () => void
  showTrace: (id: string | null) => void
  openPlan: (id: string | null) => void
  hydrate: (records: TurnRecord[]) => void
}

export const useAgent = create<AgentState>((set, get) => ({
  open: false,
  turns: [],
  busy: false,
  traceFor: null,
  planToOpen: null,
  controller: null,
  setOpen: (open) => set({ open }),
  toggle: () => set({ open: !get().open }),
  reset: () => {
    get().controller?.abort()
    set({ turns: [], busy: false, traceFor: null, controller: null })
  },
  showTrace: (id) => set({ traceFor: id }),
  openPlan: (id) => set({ planToOpen: id }),
  hydrate: (records) =>
    set((s) =>
      s.busy // an answer is streaming in: the server's copy catches up when it's done
        ? s
        : {
            turns: records.map((r) => ({
              id: r.id,
              via: r.via ?? "text",
              user: r.user,
              reply: r.reply,
              tools: r.tools.map((t) => ({ id: t.id, name: t.name, label: t.name, trace: t })),
              cards: r.cards,
              status: "done" as const,
              model: r.model,
              offline: r.offline,
              ms: r.ms,
              notice: r.notice,
            })),
          }
    ),
}))

// Each seat has its own conversation (the server keeps one per seat): a seat switch or a new day
// clears the screen, and the new seat's own turns load in.
let seat = `${useSession.getState().sessionId}:${useSession.getState().persona?.id}`
useSession.subscribe((st) => {
  const next = `${st.sessionId}:${st.persona?.id}`
  if (next !== seat) {
    seat = next
    useAgent.getState().reset()
  }
})

export function patchTurn(id: string, fn: (t: ChatTurn) => ChatTurn) {
  useAgent.setState((s) => ({ turns: s.turns.map((t) => (t.id === id ? fn(t) : t)) }))
}

/** Send one question and stream the answer in. `onCard` lets the caller act on cards (navigation).
 *  `via: "voice"` marks words from the browser's own speech recognition (the voice fallback). */
export async function ask(
  text: string,
  view: Screen,
  onCard: (card: AgentCard) => void,
  via: "text" | "voice" = "text",
  offline = false // story mode: the offline engine, so the story plays the same every time
): Promise<ChatTurn | undefined> {
  const token = useSession.getState().token
  if (!token || useAgent.getState().busy) return
  const local = `local-${Date.now()}`
  const controller = new AbortController()
  useAgent.setState((s) => ({
    busy: true,
    controller,
    turns: [
      ...s.turns,
      { id: local, via, user: text, reply: "", tools: [], cards: [], status: "streaming", model: null, offline: false, ms: 0, notice: "" },
    ],
  }))
  try {
    const res = await fetch("/api/agent/turn", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/x-ndjson", Authorization: `Bearer ${token}` },
      body: JSON.stringify({ text, view, via, offline }),
      signal: controller.signal,
    })
    if (res.status === 401) useSession.getState().clear("Your demo session expired. Pick a seat to start a fresh day.")
    if (!res.ok || !res.body) {
      let detail = res.statusText
      try {
        detail = ((await res.json()) as { detail?: string }).detail ?? detail
      } catch {
        /* not JSON */
      }
      throw new ApiError(res.status, detail)
    }
    const reader = res.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ""
    for (;;) {
      const { value, done } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      let nl = buffer.indexOf("\n")
      while (nl >= 0) {
        const line = buffer.slice(0, nl).trim()
        buffer = buffer.slice(nl + 1)
        nl = buffer.indexOf("\n")
        if (!line) continue
        const event = JSON.parse(line) as AgentEvent
        applyEvent(local, event, onCard)
      }
    }
  } catch (e) {
    const aborted = e instanceof DOMException && e.name === "AbortError"
    patchTurn(local, (t) => ({
      ...t,
      status: aborted ? "done" : "error",
      notice: aborted ? "Stopped." : e instanceof ApiError ? e.detail : "Couldn't reach PartsPilot.",
    }))
  } finally {
    useAgent.setState({ busy: false, controller: null })
  }
  return useAgent.getState().turns.find((t) => t.id === local)
}

/** Fold one streamed event into a turn (chat and voice share this). */
export function applyEvent(id: string, event: AgentEvent, onCard: (card: AgentCard) => void) {
  switch (event.type) {
    case "text":
      patchTurn(id, (t) => ({ ...t, reply: t.reply + event.delta }))
      break
    case "tool_start":
      patchTurn(id, (t) => ({ ...t, tools: [...t.tools, { id: event.id, name: event.name, label: event.label }] }))
      break
    case "tool_end":
      patchTurn(id, (t) => ({ ...t, tools: t.tools.map((x) => (x.id === event.trace.id ? { ...x, trace: event.trace } : x)) }))
      break
    case "card":
      patchTurn(id, (t) => ({ ...t, cards: [...t.cards, event.card] }))
      onCard(event.card)
      break
    case "done":
      patchTurn(id, (t) => ({ ...t, status: "done", model: event.model, offline: event.offline, ms: event.ms, notice: event.notice }))
      break
    case "error":
      patchTurn(id, (t) => ({ ...t, status: "error", notice: event.message }))
      break
  }
}

export function stop() {
  useAgent.getState().controller?.abort()
}

export function useAgentStatus(enabled: boolean) {
  const sid = useSession((s) => s.sessionId)
  const persona = useSession((s) => s.persona?.id)
  return useQuery({
    queryKey: ["agent-status", sid, persona],
    queryFn: () => api.get<AgentStatus>("/api/agent/status"),
    enabled: !!sid && enabled,
    staleTime: 15_000,
  })
}

export function useTranscript(enabled: boolean) {
  const sid = useSession((s) => s.sessionId)
  const persona = useSession((s) => s.persona?.id)
  return useQuery({
    queryKey: ["agent-turns", sid, persona],
    queryFn: () => api.get<TurnRecord[]>("/api/agent/turns"),
    enabled: !!sid && enabled,
    staleTime: Infinity,
  })
}

export function useBriefing(kind: "morning" | "end_of_day", enabled: boolean) {
  const sid = useSession((s) => s.sessionId)
  const persona = useSession((s) => s.persona?.id)
  return useQuery({
    queryKey: ["briefing", sid, persona, kind],
    queryFn: () => api.get<Briefing>(`/api/agent/briefing?kind=${kind}`),
    enabled: !!sid && enabled,
  })
}

export async function resetConversation() {
  useAgent.getState().reset()
  await api.del("/api/agent/turns")
}
