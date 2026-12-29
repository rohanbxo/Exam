import { useMemo } from 'react'
import { marked } from 'marked'
import DOMPurify from 'dompurify'
import Diagram from './Diagram.tsx'

// A block that isn't closed runs to the end of the text.
const DIAGRAM = /^[ \t]*```mermaid[^\n]*\n([\s\S]*?)(^[ \t]*```[ \t]*$|$(?![\s\S]))/gm

// Links open outside the page. In the desktop app, there would be no way back to it.
DOMPurify.addHook('afterSanitizeAttributes', (node) => {
  if (node.tagName !== 'A') return
  node.setAttribute('target', '_blank')
  node.setAttribute('rel', 'noopener noreferrer')
})

function Html({ text }: { text: string }) {
  const html = useMemo(() => {
    const rawHtml = marked.parse(text, { breaks: true, gfm: true }) as string
    return DOMPurify.sanitize(rawHtml)
  }, [text])

  // eslint-disable-next-line react/no-danger
  return <div className="prose" dangerouslySetInnerHTML={{ __html: html }} />
}

/** `writing` is true while more text may still arrive. */
export default function MarkdownRenderer({ text, writing = false }: { text: string; writing?: boolean }) {
  // Splitting on the pattern gives text, diagram, closing fence, text, and so on.
  const parts = text.split(DIAGRAM)
  return (
    <div className="markdown">
      {parts.map((part, i) => {
        if (i % 3 === 0) return part.trim() && <Html key={i} text={part} />
        if (i % 3 === 2) return null
        const closed = Boolean(parts[i + 1])
        return writing && !closed ? (
          <p key={i} className="quiet">
            Drawing a diagram…
          </p>
        ) : (
          <Diagram key={i} source={part} />
        )
      })}
    </div>
  )
}
