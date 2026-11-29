import { ChecksIcon } from "@phosphor-icons/react"
import { toast } from "sonner"

import { ApiError } from "@/lib/api/client"
import type { CustomerMessage } from "@/lib/api/types"
import { useReply } from "@/lib/governance"
import { fmtClock } from "@/lib/time"

import { TextBubble } from "./ActionCard"
import { LANG_NAME } from "./labels"

/** The SMS conversation with the customer, as their phone would show it. Drafts live in the inbox. */
export function MessageThread({ roId, messages, canSimulate }: { roId: string; messages: CustomerMessage[]; canSimulate: boolean }) {
  const reply = useReply(roId)
  const sent = messages.filter((m) => m.status === "delivered" || m.status === "replied")
  const first = sent[0]
  if (!first) return null
  return (
    <div className="rounded-xl border border-border bg-background">
      <div className="flex items-center justify-between border-b border-border px-3 py-2 text-2xs text-fg-3">
        <span>
          Texts with <span className="font-medium text-fg-2">{first.first_name}</span> · {LANG_NAME[first.language] ?? first.language}
        </span>
        <span>Number on file, never shown</span>
      </div>
      <ol className="space-y-2.5 px-3 py-3">
        {sent.map((m) => (
          <li key={m.id} className="space-y-2">
            <div className="flex flex-col items-end">
              <TextBubble body={m.body} className="max-w-[88%]" />
              <span className="mt-0.5 flex items-center gap-1 text-[0.625rem] text-fg-3">
                <ChecksIcon className="size-3 text-brand-ink" />
                Delivered {m.sent_at != null && fmtClock(m.sent_at)}
                {m.sent_by && ` · ${m.sent_by}`}
                {m.edited_by && " · edited"}
              </span>
            </div>
            {m.status === "replied" && m.reply && (
              <div className="flex flex-col items-start">
                <div className="max-w-[80%] rounded-2xl rounded-bl-sm bg-surface-3 px-3 py-2 text-[0.8125rem] text-foreground">
                  {(m.reply_index ?? 0) + 1} · {m.reply}
                </div>
                <span className="mt-0.5 text-[0.625rem] text-fg-3">{m.first_name} · {m.replied_at != null && fmtClock(m.replied_at)}</span>
              </div>
            )}
            {m.status === "delivered" && m.options.length > 0 && (
              <div className="rounded-lg border border-dashed border-border-strong px-2.5 py-2">
                <div className="mb-1.5 text-2xs text-fg-3">
                  Waiting for {m.first_name}'s reply.{canSimulate && " For the demo, answer as the customer:"}
                </div>
                {canSimulate && (
                  <div className="flex flex-wrap gap-1.5">
                    {m.options.map((o, i) => (
                      <button
                        key={o}
                        type="button"
                        disabled={reply.isPending}
                        onClick={() =>
                          reply.mutate(
                            { message: m, option: i },
                            {
                              onSuccess: () => toast(`${m.first_name} replied “${o}”`),
                              onError: (e) => toast.error("Couldn't send the reply", { description: e instanceof ApiError ? e.detail : undefined }),
                            }
                          )
                        }
                        className="rounded-full border border-border-strong bg-surface px-2.5 py-1 text-xs text-foreground transition-colors hover:border-brand/60 hover:bg-brand-soft focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none disabled:opacity-50"
                      >
                        <span className="mr-1 font-mono text-fg-3">{i + 1}</span>
                        {o}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}
          </li>
        ))}
      </ol>
    </div>
  )
}
