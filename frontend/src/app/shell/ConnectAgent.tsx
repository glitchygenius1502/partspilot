import { CheckIcon, CopyIcon, EyeIcon, EyeSlashIcon, PlugsConnectedIcon } from "@phosphor-icons/react"
import { useState } from "react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { useSession } from "@/lib/session"

function Copyable({ label, value, display, mono = true }: { label: string; value: string; display?: string; mono?: boolean }) {
  const [done, setDone] = useState(false)
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(value)
      setDone(true)
      window.setTimeout(() => setDone(false), 1500)
    } catch {
      toast.error("Couldn't copy. Select the text and copy it instead.")
    }
  }
  return (
    <div>
      <div className="mb-1 text-2xs font-medium tracking-wide text-fg-3 uppercase">{label}</div>
      <div className="flex items-start gap-2 rounded-md border border-border bg-background px-3 py-2">
        <code className={`min-w-0 flex-1 text-xs break-all text-foreground ${mono ? "font-mono" : ""}`}>{display ?? value}</code>
        <Button size="icon-sm" variant="ghost" aria-label={`Copy ${label.toLowerCase()}`} onClick={copy}>
          {done ? <CheckIcon className="text-ok" /> : <CopyIcon />}
        </Button>
      </div>
    </div>
  )
}

/** PartsPilot's tools over MCP, for any agent platform: the endpoint, this seat's token, a snippet. */
export function ConnectAgent({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const token = useSession((s) => s.token) ?? ""
  const persona = useSession((s) => s.persona)
  const [reveal, setReveal] = useState(false)
  const url = `${window.location.origin}/mcp/`
  const masked = `${token.slice(0, 10)}…${token.slice(-6)}`
  const claude = `claude mcp add --transport http partspilot ${url} --header "Authorization: Bearer ${token}"`
  const json = JSON.stringify(
    {
      mcpServers: {
        partspilot: {
          type: "http",
          url,
          headers: { Authorization: `Bearer ${token}` },
        },
      },
    },
    null,
    2
  )
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-xl">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <PlugsConnectedIcon className="size-5" /> Connect another agent
          </DialogTitle>
          <DialogDescription>
            PartsPilot's tools over MCP: risks, repair orders, sources, what-ifs, plans and drafts. The agent acts as {persona?.name} (
            {persona?.title}), sees no customer names, and anything it prepares waits in this inbox for a person.
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          <Copyable label="Endpoint (Streamable HTTP)" value={url} />
          <div>
            <div className="mb-1 flex items-center justify-between">
              <span className="text-2xs font-medium tracking-wide text-fg-3 uppercase">Bearer token (this session)</span>
              <button
                type="button"
                className="flex items-center gap-1 text-2xs text-fg-3 hover:text-foreground"
                onClick={() => setReveal((r) => !r)}
              >
                {reveal ? <EyeSlashIcon className="size-3.5" /> : <EyeIcon className="size-3.5" />} {reveal ? "Hide" : "Show"}
              </button>
            </div>
            <Copyable label="" value={token} display={reveal ? token : masked} />
          </div>
          <Copyable label="Claude Code" value={claude} display={claude.replace(token, reveal ? token : masked)} />
          <Copyable label="Any MCP client (JSON)" value={json} display={json.replace(token, reveal ? token : masked)} />
          <p className="text-xs text-fg-3">The token expires with this demo session. Ending the session cuts the agent off too.</p>
        </div>
      </DialogContent>
    </Dialog>
  )
}
