import { KeyboardIcon } from "@phosphor-icons/react"

import { NAV } from "@/app/nav"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Kbd } from "@/components/ui/kbd"
import { useHelp } from "@/lib/help"

/** One row: what it does, and how to do it (keys to press, optionally after a word like "Hold",
 *  or a phrase to say/do when there's no key at all). */
type Row = { what: string; keys?: string[]; lead?: string; say?: string }

const EVERYWHERE: Row[] = [
  { what: "Search ROs, parts, people and screens; run commands", keys: ["⌘", "K"] },
  { what: "Ask PartsPilot (chat and voice)", keys: ["⌘", "J"] },
  { what: "This list", keys: ["?"] },
  { what: "Close a panel or a proposed plan", keys: ["Esc"] },
]
const VOICE: Row[] = [
  { what: "Talk while the panel is open", lead: "Hold", keys: ["Space"] },
  { what: "Hands-free; talk over a reply to interrupt", say: "Tap the mic" },
  { what: "Answer a read-back out loud", say: "“Confirm” or “Cancel”" },
]
const GO_TO: Row[] = NAV.map((n) => ({ what: n.label, keys: n.keys.split(" ") }))

function How({ row }: { row: Row }) {
  if (row.say) return <span className="shrink-0 text-xs whitespace-nowrap text-fg-2">{row.say}</span>
  return (
    <span className="flex shrink-0 items-center gap-1 whitespace-nowrap">
      {row.lead && <span className="mr-0.5 text-xs text-fg-3">{row.lead}</span>}
      {row.keys?.map((k, i) => <Kbd key={i}>{k}</Kbd>)}
    </span>
  )
}

function Group({ title, rows }: { title: string; rows: Row[] }) {
  return (
    <section>
      <h3 className="mb-2 text-2xs font-medium tracking-wide text-fg-3 uppercase">{title}</h3>
      <ul className="space-y-2">
        {rows.map((row) => (
          <li key={row.what} className="flex items-center justify-between gap-4 text-sm">
            <span className="min-w-0 text-fg-2">{row.what}</span>
            <How row={row} />
          </li>
        ))}
      </ul>
    </section>
  )
}

export function ShortcutsDialog() {
  const open = useHelp((s) => s.shortcutsOpen)
  const setOpen = useHelp((s) => s.setShortcutsOpen)
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogContent className="sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <KeyboardIcon className="size-5" /> Keyboard shortcuts
          </DialogTitle>
          <DialogDescription>Everything has a mouse path too. These are for speed.</DialogDescription>
        </DialogHeader>
        <div className="grid gap-x-10 gap-y-6 sm:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
          <Group title="Go to" rows={GO_TO} />
          <div className="space-y-6">
            <Group title="Everywhere" rows={EVERYWHERE} />
            <Group title="Voice" rows={VOICE} />
          </div>
        </div>
      </DialogContent>
    </Dialog>
  )
}
