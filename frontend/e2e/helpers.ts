import { expect, type Page } from "@playwright/test"

export const SEATS = {
  manager: "Alex Rivera",
  parts: "Nora Chen",
  advisor: "Sam Patel",
  tech: "Maria Gonzalez",
  lot: "Jordan Lee",
  customer: "Elena",
} as const

/** Theme, and the first-visit tour already offered (each test gets a fresh browser context). */
export async function prepare(page: Page, theme: "dark" | "light" = "dark") {
  await page.addInitScript((t) => {
    localStorage.setItem("pp-theme", JSON.stringify({ state: { pref: t }, version: 0 }))
    const seats = ["sm-downtown", "pm-northgate", "adv-downtown", "tech-maria", "tech-ravi", "lot-jordan", "cust-elena"]
    const offered = Object.fromEntries(seats.map((s) => [s, true]))
    localStorage.setItem("pp-tour", JSON.stringify({ state: { offered, done: {} }, version: 0 }))
  }, theme)
}

/** Start a fresh demo day in this seat, the way a person does: from the start page. */
export async function seat(page: Page, name: string, theme: "dark" | "light" = "dark") {
  await prepare(page, theme)
  await page.goto("/start")
  await page.getByRole("list", { name: "Personas" }).getByRole("button", { name: new RegExp(name) }).first().click()
  await expect(page).not.toHaveURL(/\/start$/)
}

/** The same session as another seat (the persona menu does this; tests take the short way). */
export async function switchSeat(page: Page, personaId: string, home: string) {
  await page.goto("/start") // leave the current screen first
  await page.evaluate(async (id) => {
    const raw = JSON.parse(sessionStorage.getItem("pp-session") ?? "{}")
    const res = await fetch("/api/sessions/persona", {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${raw.state.token}` },
      body: JSON.stringify({ persona_id: id }),
    })
    const out = await res.json()
    raw.state = { ...raw.state, token: out.token, expiresAt: out.expires_at, sessionId: out.session_id, persona: out.persona }
    sessionStorage.setItem("pp-session", JSON.stringify(raw))
  }, personaId)
  await page.goto(home)
}

/** Call the API as the signed-in seat. */
export async function api<T = unknown>(page: Page, method: "GET" | "POST", path: string, body?: unknown): Promise<T> {
  return page.evaluate(
    async ({ method, path, body }) => {
      const token = JSON.parse(sessionStorage.getItem("pp-session") ?? "{}").state?.token
      const res = await fetch(path, {
        method,
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
        body: body === undefined ? undefined : JSON.stringify(body),
      })
      if (!res.ok) throw new Error(`${method} ${path}: ${res.status} ${await res.text()}`)
      return res.json()
    },
    { method, path, body }
  ) as Promise<T>
}
