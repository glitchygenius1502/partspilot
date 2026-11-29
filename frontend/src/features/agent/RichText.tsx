import { Fragment, type ReactNode } from "react"

/**
 * The few bits of formatting the agent uses (paragraphs, bullets, **bold**, `code`), built as
 * React elements. Model output is never treated as HTML: there is no innerHTML anywhere here.
 */
function inline(text: string): ReactNode[] {
  const out: ReactNode[] = []
  const re = /(\*\*[^*]+\*\*|`[^`]+`)/g
  let last = 0
  let m: RegExpExecArray | null
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index))
    const token = m[0]
    out.push(
      token.startsWith("**") ? (
        <strong key={m.index} className="font-semibold text-foreground">
          {token.slice(2, -2)}
        </strong>
      ) : (
        <code key={m.index} className="rounded-xs bg-surface-3 px-1 font-mono text-[0.85em]">
          {token.slice(1, -1)}
        </code>
      )
    )
    last = m.index + token.length
  }
  if (last < text.length) out.push(text.slice(last))
  return out
}

export function RichText({ text }: { text: string }) {
  const blocks: ReactNode[] = []
  let bullets: string[] = []
  const flush = (key: number) => {
    if (!bullets.length) return
    blocks.push(
      <ul key={`ul-${key}`} className="my-1.5 space-y-1 pl-4">
        {bullets.map((b, i) => (
          <li key={i} className="list-disc marker:text-fg-4">
            {inline(b)}
          </li>
        ))}
      </ul>
    )
    bullets = []
  }
  text.split("\n").forEach((raw, i) => {
    const line = raw.trimEnd()
    const bullet = /^\s*(?:[-*•]|\d+\.)\s+(.*)$/.exec(line)
    if (bullet) {
      bullets.push(bullet[1] ?? "")
      return
    }
    flush(i)
    if (line.trim()) blocks.push(<p key={i} className="my-1 first:mt-0">{inline(line)}</p>)
  })
  flush(-1)
  return <Fragment>{blocks}</Fragment>
}
