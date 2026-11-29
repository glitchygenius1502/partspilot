/** Gapless playback of PartsPilot's 24 kHz PCM reply, with an instant stop for barge-in. */

const RATE = 24_000
const LEAD_S = 0.06 // first chunk starts slightly ahead so network jitter doesn't click

export class PcmPlayer {
  readonly analyser: AnalyserNode
  private readonly out: GainNode
  private next = 0
  private readonly live = new Set<AudioBufferSourceNode>()
  private readonly ctx: AudioContext

  constructor(ctx: AudioContext) {
    this.ctx = ctx
    this.out = ctx.createGain()
    this.analyser = ctx.createAnalyser()
    this.analyser.fftSize = 512
    this.analyser.smoothingTimeConstant = 0.6
    this.out.connect(this.analyser)
    this.analyser.connect(ctx.destination)
  }

  push(data: ArrayBuffer) {
    const usable = data.byteLength - (data.byteLength % 2)
    if (usable <= 0) return
    const pcm = new Int16Array(data, 0, usable / 2)
    const samples = new Float32Array(pcm.length)
    for (let i = 0; i < pcm.length; i++) samples[i] = (pcm[i] ?? 0) / 0x8000
    const buffer = this.ctx.createBuffer(1, samples.length, RATE)
    buffer.copyToChannel(samples, 0)
    const source = this.ctx.createBufferSource()
    source.buffer = buffer
    source.connect(this.out)
    const at = Math.max(this.next, this.ctx.currentTime + LEAD_S)
    source.start(at)
    this.next = at + buffer.duration
    this.live.add(source)
    source.onended = () => this.live.delete(source)
  }

  /** Stop now and drop anything queued (the person started talking). */
  flush() {
    for (const s of this.live) {
      try {
        s.stop()
      } catch {
        /* already stopped */
      }
    }
    this.live.clear()
    this.next = 0
  }

  get playing(): boolean {
    return this.next > this.ctx.currentTime
  }
}

/** 0–1 loudness from an analyser, for the orb. */
export function levelOf(analyser: AnalyserNode | null, buf: Float32Array<ArrayBuffer>): number {
  if (!analyser) return 0
  analyser.getFloatTimeDomainData(buf)
  let sum = 0
  for (const v of buf) sum += v * v
  return Math.min(1, Math.sqrt(sum / buf.length) * 4)
}
