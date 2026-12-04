import { useRef } from "react"

/**
 * React to a mutation's result even if the component that started it is gone by then. A live
 * update can remove a card (approved, counted, started) before its own request returns, and
 * TanStack Query skips the callbacks passed to `mutate` once their component has unmounted, so
 * the person would never hear what happened. The promise from `mutateAsync` always settles.
 */
export function whenDone<T>(run: Promise<T>, onSuccess: (value: T) => void, onError: (error: unknown) => void): void {
  run.then(onSuccess, onError).catch((e: unknown) => console.error(e))
}

/** One request at a time from a button: a second click before the first answer is ignored (a
 * double-click mustn't send the same decision twice and report the duplicate as an error). */
export function useOneAtATime() {
  const busy = useRef(false)
  return <T,>(start: () => Promise<T>, onSuccess: (value: T) => void, onError: (error: unknown) => void) => {
    if (busy.current) return
    busy.current = true
    whenDone(
      start().finally(() => {
        busy.current = false
      }),
      onSuccess,
      onError
    )
  }
}
