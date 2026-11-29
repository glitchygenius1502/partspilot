import { create } from "zustand"

import type { WorldEvent, WsDelta, WsMessage } from "@/lib/api/types"

export type LiveStatus = "idle" | "connecting" | "live" | "reconnecting" | "closed"

type EventListener = (event: WorldEvent) => void
type ResyncListener = () => void
type DeltaListener = (delta: WsDelta) => void

interface LiveState {
  status: LiveStatus
  clock: number
  running: boolean
  speed: number
  pausedFor: string | null
  disruptions: boolean
  events: WorldEvent[]
  lastMessageAt: number | null
}

export const useLive = create<LiveState>(() => ({
  status: "idle",
  clock: 450,
  running: false,
  speed: 60,
  pausedFor: null,
  disruptions: false,
  events: [],
  lastMessageAt: null,
}))

const MAX_EVENTS = 300
const HEARTBEAT_MS = 20_000
const listeners = new Set<EventListener>()
const resyncListeners = new Set<ResyncListener>()
const deltaListeners = new Set<DeltaListener>()

let socket: WebSocket | null = null
let currentToken: string | null = null
let retry = 0
let retryTimer: number | undefined
let heartbeat: number | undefined
let failedOpens = 0 // consecutive attempts that never opened: past a few, the session is gone
const MAX_FAILED_OPENS = 4

export function onWorldEvent(listener: EventListener): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

/** Everything that changed because of one event, ready to merge into cached views. */
export function onDelta(listener: DeltaListener): () => void {
  deltaListeners.add(listener)
  return () => deltaListeners.delete(listener)
}

/** Called when the server says this client fell behind and must re-fetch state. */
export function onResync(listener: ResyncListener): () => void {
  resyncListeners.add(listener)
  return () => resyncListeners.delete(listener)
}

function handle(message: WsMessage) {
  useLive.setState({ lastMessageAt: Date.now() })
  switch (message.kind) {
    case "hello":
      retry = 0
      useLive.setState({ status: "live", clock: message.clock })
      break
    case "clock":
      useLive.setState({
        clock: message.clock,
        running: message.running,
        speed: message.speed,
        pausedFor: message.paused_for,
        disruptions: message.disruptions,
      })
      break
    case "event": {
      const event = message.event
      useLive.setState((s) => ({
        events: [event, ...s.events].slice(0, MAX_EVENTS),
        clock: Math.max(s.clock, event.t),
      }))
      for (const l of listeners) l(event)
      break
    }
    case "delta":
      useLive.setState((s) => ({ clock: Math.max(s.clock, message.clock) }))
      for (const l of deltaListeners) l(message)
      break
    case "resync":
      for (const l of resyncListeners) l()
      break
    case "pong":
      break
  }
}

function socketUrl() {
  const proto = window.location.protocol === "https:" ? "wss" : "ws"
  return `${proto}://${window.location.host}/api/ws`
}

// The token rides in Sec-WebSocket-Protocol, never in the URL (keeps it out of logs and history).
const protocols = (token: string) => ["partspilot", `auth.${token}`]

function scheduleReconnect() {
  if (!currentToken) return
  const delay = Math.min(10_000, 500 * 2 ** retry) + Math.random() * 250
  retry += 1
  useLive.setState({ status: "reconnecting" })
  retryTimer = window.setTimeout(() => open(), delay)
}

function open() {
  if (!currentToken) return
  useLive.setState((s) => ({ status: s.status === "reconnecting" ? "reconnecting" : "connecting" }))
  const ws = new WebSocket(socketUrl(), protocols(currentToken))
  socket = ws
  ws.onmessage = (e) => {
    try {
      handle(JSON.parse(e.data as string) as WsMessage)
    } catch {
      /* ignore malformed frames */
    }
  }
  let opened = false
  ws.onopen = () => {
    opened = true
    failedOpens = 0
    if (retry > 0) for (const l of resyncListeners) l() // we missed events while disconnected
    window.clearInterval(heartbeat)
    heartbeat = window.setInterval(() => ws.readyState === WebSocket.OPEN && ws.send("ping"), HEARTBEAT_MS)
  }
  ws.onclose = (e) => {
    window.clearInterval(heartbeat)
    if (socket !== ws) return
    socket = null
    if (!opened) failedOpens += 1
    // 1008 = the server rejected the session token; repeated failed handshakes mean the same thing.
    if (e.code === 1008 || !currentToken || failedOpens >= MAX_FAILED_OPENS) {
      currentToken = null
      useLive.setState({ status: "closed" })
    } else scheduleReconnect()
  }
}

export function connectLive(token: string) {
  if (token === currentToken && socket) return
  disconnectLive()
  currentToken = token
  retry = 0
  failedOpens = 0
  useLive.setState({ events: [] })
  open()
}

export function disconnectLive() {
  currentToken = null
  window.clearTimeout(retryTimer)
  window.clearInterval(heartbeat)
  const ws = socket
  socket = null
  ws?.close()
  useLive.setState({ status: "idle" })
}
