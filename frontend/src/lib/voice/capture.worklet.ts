/**
 * Mic capture, off the main thread: whatever rate the device runs at, down to 16 kHz mono 16-bit
 * PCM (what Gemini Live expects) in 100 ms chunks. Averaging the samples between output points is a
 * simple low-pass, which keeps the downsampling from aliasing.
 */

declare const sampleRate: number
declare function registerProcessor(name: string, processor: new () => AudioWorkletProcessorLike): void
interface AudioWorkletProcessorLike {
  readonly port: MessagePort
  process(inputs: Float32Array[][]): boolean
}
declare const AudioWorkletProcessor: { prototype: AudioWorkletProcessorLike; new (): AudioWorkletProcessorLike }

const TARGET_RATE = 16_000
const CHUNK = 1_600 // 100 ms at 16 kHz

class Capture extends AudioWorkletProcessor {
  private readonly step = sampleRate / TARGET_RATE
  private phase = 0
  private sum = 0
  private n = 0
  private out = new Int16Array(CHUNK)
  private k = 0

  process(inputs: Float32Array[][]): boolean {
    const channel = inputs[0]?.[0]
    if (!channel) return true
    for (let i = 0; i < channel.length; i++) {
      this.sum += channel[i] ?? 0
      this.n += 1
      this.phase += 1
      if (this.phase < this.step) continue
      this.phase -= this.step
      const v = Math.max(-1, Math.min(1, this.sum / this.n))
      this.sum = 0
      this.n = 0
      this.out[this.k++] = v < 0 ? v * 0x8000 : v * 0x7fff
      if (this.k === CHUNK) {
        this.port.postMessage(this.out.buffer, [this.out.buffer])
        this.out = new Int16Array(CHUNK)
        this.k = 0
      }
    }
    return true
  }
}

registerProcessor("pp-capture", Capture)
