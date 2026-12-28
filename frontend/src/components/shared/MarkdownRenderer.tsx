import { useMemo } from 'react'
import { marked } from 'marked'
import DOMPurify from 'dompurify'

export default function MarkdownRenderer({ text }: { text: string }) {
  const html = useMemo(() => {
    const rawHtml = marked.parse(text, { breaks: true, gfm: true }) as string
    return DOMPurify.sanitize(rawHtml)
  }, [text])

  // eslint-disable-next-line react/no-danger
  return <div className="markdown" dangerouslySetInnerHTML={{ __html: html }} />
}
