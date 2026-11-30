/**
 * React to a mutation's result even if the component that started it is gone by then. A live
 * update can remove a card (approved, counted, started) before its own request returns, and
 * TanStack Query skips the callbacks passed to `mutate` once their component has unmounted, so
 * the person would never hear what happened. The promise from `mutateAsync` always settles.
 */
export function whenDone<T>(run: Promise<T>, onSuccess: (value: T) => void, onError: (error: unknown) => void): void {
  run.then(onSuccess, onError).catch((e: unknown) => console.error(e))
}
