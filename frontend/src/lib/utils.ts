export { cn } from "cn"

export function initials(name: string): string {
  return name
    .split(/\s+/)
    .map((p) => p[0] ?? "")
    .join("")
    .slice(0, 2)
    .toUpperCase()
}

/** Escape and shortcuts belong to the field (or open menu) the person is typing in, not the page. */
export function isTypingTarget(e: KeyboardEvent): boolean {
  if (e.defaultPrevented) return true
  const el = e.target as HTMLElement | null
  if (!el) return false
  if (el.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName)) return true
  return !!el.closest("[role='dialog'],[role='menu'],[role='listbox'],[data-radix-popper-content-wrapper]")
}
