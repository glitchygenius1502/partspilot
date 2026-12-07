/** Simulated-day time helpers. All times are minutes since 00:00 (backend convention). */

export type Minute = number

export function fmtClock(t: Minute, opts: { seconds?: boolean; suffix?: boolean } = {}): string {
  if (t >= 1440) return `Tomorrow ${fmtClock(t - 1440, opts)}`
  const suffix = opts.suffix ?? true
  const total = Math.max(0, Math.floor(t))
  const h24 = Math.floor(total / 60) % 24
  const m = total % 60
  const h12 = h24 % 12 === 0 ? 12 : h24 % 12
  const mm = String(m).padStart(2, "0")
  return suffix ? `${h12}:${mm} ${h24 < 12 ? "AM" : "PM"}` : `${h12}:${mm}`
}

/** A time as a customer reads it in their language (matches the texts the store sends). */
export function fmtClockIn(t: Minute, lang: "en" | "es" | "hi"): string {
  const later = t >= 1440
  const total = Math.max(0, Math.floor(t)) % 1440
  const h24 = Math.floor(total / 60)
  const mm = String(total % 60).padStart(2, "0")
  const h12 = h24 % 12 === 0 ? 12 : h24 % 12
  if (lang === "es") return `${h12}:${mm} ${h24 < 12 ? "a. m." : "p. m."}${later ? " de mañana" : ""}`
  if (lang === "hi") return `${later ? "कल " : ""}${h24 < 12 ? "सुबह" : h24 < 16 ? "दोपहर" : "शाम"} ${h12}:${mm}`
  return `${later ? "tomorrow " : ""}${h12}:${mm} ${h24 < 12 ? "AM" : "PM"}`
}

/** "11:00–11:55 AM" within a half-day, "11:00 AM–12:55 PM" across noon. */
export function fmtRange(start: Minute, end: Minute): string {
  const sameHalf = start < 720 === end < 720
  return sameHalf ? `${fmtClock(start, { suffix: false })}–${fmtClock(end)}` : `${fmtClock(start)}–${fmtClock(end)}`
}

export function fmtHourTick(t: Minute): string {
  const h24 = Math.floor(t / 60) % 24
  const h12 = h24 % 12 === 0 ? 12 : h24 % 12
  return `${h12}${h24 < 12 ? "a" : "p"}`
}

export function fmtDuration(minutes: number): string {
  const sign = minutes < 0 ? "−" : ""
  const abs = Math.abs(Math.round(minutes))
  const h = Math.floor(abs / 60)
  const m = abs % 60
  if (h === 0) return `${sign}${m}m`
  if (m === 0) return `${sign}${h}h`
  return `${sign}${h}h ${m}m`
}

export function fmtHours(hours: number, digits = 1): string {
  return `${hours.toFixed(digits)} h`
}

/** Indian rupees, whole, with Indian digit grouping: ₹1,23,456. */
export const inr = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 })

/** A yearly figure the Indian way: ₹7.6 lakh, or ₹1.2 crore. */
export function lakh(value: number): string {
  const sign = value < 0 ? "-" : ""
  const v = Math.abs(value)
  return v >= 1e7 ? `${sign}₹${(v / 1e7).toFixed(1)} crore` : `${sign}₹${(v / 1e5).toFixed(1)} lakh`
}
