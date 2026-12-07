/**
 * Talk to PartsPilot.
 *
 * Primary path: the mic streams 16 kHz PCM over /api/voice/ws to a Gemini Live session relayed by
 * our backend (the key never reaches the browser); the spoken reply streams back and plays here.
 * Fallback (no Live, no quota): the browser's own speech recognition → the chat agent → the
 * browser's speech synthesis.
 *
 * Hold the mic (or Space) to talk; a quick tap switches to hands-free, where the mic stays open
 * and you can talk over a reply to interrupt it.
 */
import { toast } from "sonner"
import { create } from "zustand"

import { applyEvent, ask, patchTurn, useAgent, type ChatTurn, type Screen } from "@/lib/agent"
import type { AgentCard, ArmedNoticeT, DecidedT, VoiceEvent } from "@/lib/api/types"
import { useSession } from "@/lib/session"

import workletUrl from "./capture.worklet.ts?worker&url"
import { PcmPlayer } from "./player"

export type VoiceLang = "en-US" | "es-US" | "hi-IN"
export type Phase = "off" | "connecting" | "ready" | "listening" | "thinking" | "speaking"
type Engine = "live" | "browser"

interface VoiceState {
  engine: Engine | null
  phase: Phase
  handsFree: boolean
  holding: boolean
  heard: string
  armed: ArmedNoticeT | null
  decided: Record<string, DecidedT>
  notice: string | null
  lang: VoiceLang
  model: string | null
}

const LANG_KEY = "pp-voice-lang"
const TAP_MS = 250
const MAX_PENDING = 30 // 3 s of audio captured while the socket opens

function initialLang(): VoiceLang {
  const saved = typeof localStorage !== "undefined" ? localStorage.getItem(LANG_KEY) : null
  if (saved === "en-US" || saved === "es-US" || saved === "hi-IN") return saved
  const nav = typeof navigator !== "undefined" ? navigator.language.toLowerCase() : "en"
  return nav.startsWith("es") ? "es-US" : nav.startsWith("hi") ? "hi-IN" : "en-US"
}

export const useVoice = create<VoiceState>(() => ({
  engine: null,
  phase: "off",
  handsFree: false,
  holding: false,
  heard: "",
  armed: null,
  decided: {},
  notice: null,
  lang: initialLang(),
  model: null,
}))
const set = (s: Partial<VoiceState>) => useVoice.setState(s)

// --- Capabilities ------------------------------------------------------------------------------

interface RecognitionResult {
  readonly isFinal: boolean
  readonly 0: { transcript: string }
}
interface RecognitionEvent {
  readonly resultIndex: number
  readonly results: ArrayLike<RecognitionResult>
}
interface Recognition {
  lang: string
  interimResults: boolean
  continuous: boolean
  maxAlternatives: number
  onresult: ((e: RecognitionEvent) => void) | null
  onerror: ((e: { error: string }) => void) | null
  onend: (() => void) | null
  start(): void
  stop(): void
  abort(): void
}
type RecognitionCtor = new () => Recognition

function recognitionCtor(): RecognitionCtor | null {
  const w = window as unknown as { SpeechRecognition?: RecognitionCtor; webkitSpeechRecognition?: RecognitionCtor }
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null
}

export function voiceSupport(): { mic: boolean; browser: boolean } {
  if (typeof window === "undefined") return { mic: false, browser: false }
  const mic = !!navigator.mediaDevices?.getUserMedia && typeof AudioWorkletNode !== "undefined" && window.isSecureContext
  return { mic, browser: !!recognitionCtor() && "speechSynthesis" in window }
}

// --- Wiring from the dock ----------------------------------------------------------------------

let onCard: (card: AgentCard) => void = () => {}
let currentView: () => Screen = () => "other"
let preferLive = true

export function configureVoice(opts: { onCard: (card: AgentCard) => void; view: () => Screen; live: boolean }) {
  onCard = opts.onCard
  currentView = opts.view
  preferLive = opts.live
}

export function setVoiceLang(lang: VoiceLang) {
  localStorage.setItem(LANG_KEY, lang)
  set({ lang })
}

// --- Audio graph -------------------------------------------------------------------------------

let ctx: AudioContext | null = null
let mic: MediaStream | null = null
let micSource: MediaStreamAudioSourceNode | null = null
let capture: AudioWorkletNode | null = null
let inAnalyser: AnalyserNode | null = null
let player: PcmPlayer | null = null
let sending = false // frames go to the socket (or wait in `pending` while it opens)
let wantSend = false // someone is holding the mic (or hands-free is on); checked after every await
let endPending = false // the person let go before the socket was ready: end the utterance once it is
let pending: ArrayBuffer[] = []
let audioOpening: Promise<void> | null = null

/** One mic, however many presses arrive while the permission prompt is up. */
function openAudio(): Promise<void> {
  audioOpening ??= startAudio().finally(() => {
    audioOpening = null
  })
  return audioOpening
}

async function startAudio(): Promise<void> {
  if (!ctx || ctx.state === "closed") {
    ctx = new AudioContext({ latencyHint: "interactive" })
    await ctx.audioWorklet.addModule(workletUrl)
    player = new PcmPlayer(ctx)
  }
  // Never hang on a device that won't start (no output device): capture still works without it.
  if (ctx.state === "suspended") await Promise.race([ctx.resume(), new Promise((r) => window.setTimeout(r, 1200))])
  if (!mic) {
    mic = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    })
    if (!ctx) return
    micSource = ctx.createMediaStreamSource(mic)
    inAnalyser = ctx.createAnalyser()
    inAnalyser.fftSize = 512
    capture = new AudioWorkletNode(ctx, "pp-capture", { numberOfInputs: 1, numberOfOutputs: 1, channelCount: 1 })
    capture.port.onmessage = (e: MessageEvent<ArrayBuffer>) => {
      if (!sending) return
      if (ws?.readyState === WebSocket.OPEN && live) ws.send(e.data)
      else if (pending.length < MAX_PENDING) pending.push(e.data)
    }
    micSource.connect(inAnalyser)
    micSource.connect(capture)
    capture.connect(ctx.destination) // silent: the processor writes no output, but must be pulled
  }
}

function closeMic() {
  sending = false
  pending = []
  capture?.port.close()
  capture?.disconnect()
  micSource?.disconnect()
  mic?.getTracks().forEach((t) => t.stop())
  mic = micSource = capture = inAnalyser = null
}

/** Analysers for the orb: the mic while listening, the reply while speaking. */
export function voiceAnalysers(): { input: AnalyserNode | null; output: AnalyserNode | null } {
  return { input: inAnalyser, output: player?.analyser ?? null }
}

// --- Live engine -------------------------------------------------------------------------------

let ws: WebSocket | null = null
let live = false // the socket said voice_ready
let turnId: string | null = null

function settle() {
  const s = useVoice.getState()
  if (s.phase === "speaking" && player?.playing) return
  if (s.phase === "connecting" && !live) return
  set({ phase: sending ? "listening" : s.engine ? "ready" : "off" })
}

function newTurn(id: string, user: string) {
  turnId = id
  const turn: ChatTurn = {
    id,
    via: "voice",
    user,
    reply: "",
    tools: [],
    cards: [],
    status: "streaming",
    model: useVoice.getState().model,
    offline: false,
    ms: 0,
    notice: "",
  }
  useAgent.setState((s) => ({ turns: [...s.turns, turn] }))
}

function onEvent(e: VoiceEvent) {
  switch (e.type) {
    case "turn_start":
      newTurn(e.turn_id, e.typed)
      set({ heard: e.typed })
      return
    case "heard":
      if (turnId) patchTurn(turnId, (t) => ({ ...t, user: t.user + e.delta }))
      set({ heard: useVoice.getState().heard + e.delta, ...(sending ? {} : { phase: "thinking" }) })
      return
    case "interrupted":
      player?.flush()
      settle()
      return
    case "armed":
      set({ armed: e })
      return
    case "disarmed":
      set({ armed: null })
      return
    case "decided":
      set({ decided: { ...useVoice.getState().decided, [e.ref]: e } })
      if (e.outcome === "done") toast.success("Confirmed by voice", { description: e.message })
      else if (e.outcome === "failed") toast.error("That didn't go through", { description: e.message })
      else toast("Cancelled by voice. Nothing changed.", { description: e.message })
      return
    case "voice_closed":
      if (e.message) set({ notice: e.message })
      if (e.reason === "unavailable" && voiceSupport().browser) set({ engine: "browser" })
      return
    case "voice_ready":
      return
    case "tool_start":
      set({ phase: "thinking" })
      break
    case "done":
      if (turnId === e.turn_id) set({ heard: "" })
      break
  }
  if (turnId) applyEvent(turnId, e, onCard)
  if (e.type === "done") window.setTimeout(settle, 50)
}

let liveOpening: Promise<boolean> | null = null

/** One socket, however many presses arrive while it opens. */
function openLive(): Promise<boolean> {
  if (ws && live && ws.readyState === WebSocket.OPEN) return Promise.resolve(true)
  liveOpening ??= connectLive().finally(() => {
    liveOpening = null
  })
  return liveOpening
}

function connectLive(): Promise<boolean> {
  const token = useSession.getState().token
  if (!token) return Promise.resolve(false)
  set({ phase: "connecting", notice: null })
  return new Promise((resolve) => {
    const proto = location.protocol === "https:" ? "wss" : "ws"
    const sock = new WebSocket(`${proto}://${location.host}/api/voice/ws`, ["partspilot", `auth.${token}`])
    sock.binaryType = "arraybuffer"
    ws = sock
    live = false
    sock.onmessage = (m: MessageEvent<string | ArrayBuffer>) => {
      if (ws !== sock) return
      if (typeof m.data !== "string") {
        player?.push(m.data)
        if (useVoice.getState().phase !== "speaking") set({ phase: "speaking" })
        return
      }
      const e = JSON.parse(m.data) as VoiceEvent
      if (e.type === "voice_ready") {
        live = true
        sock.send(JSON.stringify({ type: "view", view: currentView() }))
        for (const chunk of pending) sock.send(chunk)
        pending = []
        if (endPending) sock.send(JSON.stringify({ type: "end" }))
        set({ engine: "live", model: e.model, phase: sending ? "listening" : endPending ? "thinking" : "ready" })
        endPending = false
        resolve(true)
        return
      }
      onEvent(e)
    }
    sock.onclose = () => {
      if (ws !== sock) return
      const wasLive = live
      ws = null
      live = false
      if (turnId) patchTurn(turnId, (t) => (t.status === "streaming" ? { ...t, status: "done" } : t))
      turnId = null
      closeMic()
      player?.flush()
      wantSend = endPending = false
      set({ phase: "off", handsFree: false, holding: false, heard: "", armed: null })
      if (!wasLive) resolve(false)
    }
  })
}

// --- Browser engine (fallback) -----------------------------------------------------------------

let recognition: Recognition | null = null

function startRecognition() {
  const Ctor = recognitionCtor()
  if (!Ctor) return
  window.speechSynthesis.cancel()
  const r = new Ctor()
  r.lang = useVoice.getState().lang
  r.interimResults = true
  r.continuous = false
  r.maxAlternatives = 1
  let final = ""
  r.onresult = (e) => {
    let interim = ""
    for (let i = e.resultIndex; i < e.results.length; i++) {
      const res = e.results[i]
      if (!res) continue
      if (res.isFinal) final += res[0].transcript
      else interim += res[0].transcript
    }
    set({ heard: (final + interim).trim() })
  }
  r.onerror = (e) => {
    if (e.error === "not-allowed" || e.error === "service-not-allowed") toast.error("Microphone blocked", { description: "Allow the mic for this site to talk to PartsPilot." })
    else if (e.error !== "no-speech" && e.error !== "aborted") toast.error("Didn't catch that", { description: e.error })
  }
  r.onend = () => {
    recognition = null
    const text = (final || useVoice.getState().heard).trim()
    set({ holding: false })
    if (!text) {
      set({ phase: "ready", heard: "" })
      return
    }
    set({ phase: "thinking" })
    void ask(text, currentView(), onCard, "voice").then((turn) => {
      set({ heard: "" })
      if (turn?.reply && turn.status !== "error") speak(turn.reply)
      else set({ phase: "ready" })
    })
  }
  recognition = r
  set({ engine: "browser", phase: "listening", heard: "" })
  r.start()
}

/** What to say out loud: the first paragraph, without markdown, at most ~2 sentences. */
export function spokenText(reply: string): string {
  const para = reply.split(/\n\s*\n/)[0] ?? reply
  const plain = para
    .replace(/\*\*([^*]+)\*\*/g, "$1")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/^\s*[-•*]\s+/gm, "")
    .replace(/\s+/g, " ")
    .trim()
  // Sentence ends are punctuation followed by a space, so "₹2,240.50" and "10:05 a.m." stay whole.
  const sentences = plain.split(/(?<=[.!?।])\s+/)
  return sentences.slice(0, 2).join(" ").trim().slice(0, 320)
}

function speak(reply: string) {
  const text = spokenText(reply)
  if (!text) return set({ phase: "ready" })
  const lang = /[ऀ-ॿ]/.test(text) ? "hi-IN" : useVoice.getState().lang
  const u = new SpeechSynthesisUtterance(text)
  u.lang = lang
  const voices = window.speechSynthesis.getVoices().filter((v) => v.lang.replace("_", "-").startsWith(lang.slice(0, 2)))
  u.voice = voices.find((v) => /google|samantha|paulina|lekha|natural/i.test(v.name)) ?? voices[0] ?? null
  u.rate = 1.04
  u.onend = u.onerror = () => {
    if (useVoice.getState().phase === "speaking") set({ phase: "ready" })
  }
  set({ phase: "speaking" })
  window.speechSynthesis.speak(u)
}

// --- Controls ----------------------------------------------------------------------------------

let pressedAt = 0

function engineFor(): Engine | null {
  const support = voiceSupport()
  const chosen = useVoice.getState().engine
  if (chosen === "browser") return support.browser ? "browser" : null
  if (preferLive && support.mic) return "live"
  return support.browser ? "browser" : null
}

/** Mic button or Space pressed: barge in on any reply and start listening. */
export async function pressStart() {
  const engine = engineFor()
  if (!engine) {
    toast("Voice isn't available in this browser", { description: "Use Chrome, Edge or Safari, or type your question." })
    return
  }
  pressedAt = performance.now()
  wantSend = true
  set({ holding: true, notice: null })
  player?.flush()
  if ("speechSynthesis" in window) window.speechSynthesis.cancel()
  if (engine === "browser") {
    if (!recognition) startRecognition()
    return
  }
  if (!live) set({ phase: "connecting" }) // feedback while the mic permission prompt is up
  try {
    await openAudio()
  } catch {
    wantSend = false
    set({ holding: false, phase: "off" })
    toast.error("Microphone blocked", { description: "Allow the mic for this site to talk to PartsPilot." })
    return
  }
  // The person may have let go while the permission prompt was up: only send if they still mean it.
  sending = wantSend
  if (sending && live) set({ phase: "listening" })
  const ok = await openLive()
  if (!ok) {
    sending = wantSend = false
    pending = []
    closeMic()
    if (voiceSupport().browser) {
      set({ engine: "browser", phase: "ready", handsFree: false })
      startRecognition() // one utterance; it ends on its own after a pause
    } else set({ phase: "off" })
    return
  }
  sending = wantSend
  set({ phase: sending ? "listening" : useVoice.getState().phase === "thinking" ? "thinking" : "ready" })
}

/** Released: a short tap toggles hands-free; a hold ends the utterance. */
export function pressEnd() {
  const held = performance.now() - pressedAt
  const s = useVoice.getState()
  set({ holding: false })
  if (s.engine === "browser" || recognition) {
    wantSend = false
    if (held >= TAP_MS) recognition?.stop()
    return
  }
  if (held < TAP_MS) {
    const handsFree = !s.handsFree
    set({ handsFree })
    wantSend = handsFree
    if (handsFree) sending = !!mic
    else stopSending()
    return
  }
  if (!s.handsFree) {
    wantSend = false
    stopSending()
  }
}

let thinkingTimer: number | null = null

function stopSending() {
  if (!sending) return
  sending = false
  if (ws?.readyState === WebSocket.OPEN && live) ws.send(JSON.stringify({ type: "end" }))
  else endPending = true
  set({ phase: "thinking" })
  // If nothing was said, don't sit on "thinking": fall back once the reply doesn't come.
  if (thinkingTimer) window.clearTimeout(thinkingTimer)
  thinkingTimer = window.setTimeout(() => {
    const streaming = useAgent.getState().turns.some((t) => t.id === turnId && t.status === "streaming")
    if (useVoice.getState().phase === "thinking" && !streaming) settle()
  }, 4000)
}

/** Typed text while voice is on goes into the same spoken conversation. */
export function sendVoiceText(text: string): boolean {
  if (!ws || !live || ws.readyState !== WebSocket.OPEN) return false
  player?.flush()
  ws.send(JSON.stringify({ type: "text", text }))
  set({ phase: "thinking" })
  return true
}

export function notifyView(view: Screen) {
  if (ws && live && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: "view", view }))
}

export function voiceConnected(): boolean {
  return live
}

/** Hang up: close the socket and release the mic. */
export function endVoice() {
  recognition?.abort()
  recognition = null
  if ("speechSynthesis" in window) window.speechSynthesis.cancel()
  if (ws) {
    try {
      if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: "stop" }))
      ws.close()
    } catch {
      /* closing anyway */
    }
  }
  ws = null
  live = false
  wantSend = endPending = false
  closeMic()
  player?.flush()
  set({ phase: "off", handsFree: false, holding: false, heard: "", armed: null, engine: null })
}

// Speaking → listening once the queued reply has actually finished playing.
if (typeof window !== "undefined") {
  window.setInterval(() => {
    if (useVoice.getState().phase === "speaking" && player && !player.playing && useVoice.getState().engine === "live") settle()
  }, 150)
}
