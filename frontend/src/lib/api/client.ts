import { useSession } from "@/lib/session"

export class ApiError extends Error {
  readonly status: number
  readonly detail: string

  constructor(status: number, detail: string) {
    super(`${status}: ${detail}`)
    this.status = status
    this.detail = detail
  }
}

type Body = Record<string, unknown> | unknown[]

async function request<T>(method: string, path: string, body?: Body, token?: string | null): Promise<T> {
  const auth = token === undefined ? useSession.getState().token : token
  const headers: Record<string, string> = { Accept: "application/json" }
  if (body !== undefined) headers["Content-Type"] = "application/json"
  if (auth) headers.Authorization = `Bearer ${auth}`

  let res: Response
  try {
    res = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) })
  } catch {
    throw new ApiError(0, "Can't reach the PartsPilot server. Is the backend running?")
  }

  if (res.status === 401 && auth) {
    // Sandbox expired or server restarted: drop the session so the app returns to the persona picker.
    useSession.getState().clear("Your demo session expired. Pick a seat to start a fresh day.")
  }
  if (!res.ok) {
    let detail = res.statusText
    try {
      const data = (await res.json()) as { detail?: unknown }
      if (typeof data.detail === "string") detail = data.detail
      else if (Array.isArray(data.detail)) detail = "Some values aren't valid. Check the highlighted fields."
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, detail)
  }
  if (res.status === 204) return undefined as T
  return (await res.json()) as T
}

export const api = {
  get: <T>(path: string) => request<T>("GET", path),
  post: <T>(path: string, body?: Body) => request<T>("POST", path, body ?? {}),
  put: <T>(path: string, body: Body) => request<T>("PUT", path, body),
  del: <T = void>(path: string) => request<T>("DELETE", path),
  postAnon: <T>(path: string, body?: Body) => request<T>("POST", path, body ?? {}, null),
}
