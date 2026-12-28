import { useEffect, useRef } from 'react'
import type { DocumentPage } from '../../api/types.ts'
import { pageLabel } from '../shared/Passages.tsx'
import { findPassage, scrollToRange, showHighlight } from './highlight.ts'

interface TextPagesProps {
  name: string
  pages: DocumentPage[]
  startPage?: number
  passage?: string
}

/** A document as plain text, for files a browser can't show and for scans. */
export default function TextPages({ name, pages, startPage, passage }: TextPagesProps) {
  const scroller = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const container = scroller.current
    if (!container) return
    const page = container.querySelector(`[data-page-number="${startPage}"]`)
    page?.scrollIntoView()
    const ranges = passage ? findPassage(page ?? container, passage) : []
    if (ranges[0]) scrollToRange(container, ranges[0])
    showHighlight(ranges)
    return () => showHighlight([])
  }, [pages, startPage, passage])

  return (
    <div className="text-pages" ref={scroller}>
      {pages.map(({ number, text, scanned }) => (
        <section key={number} data-page-number={number ?? undefined}>
          {(number || scanned) && (
            <p className="where">
              {number && <b>{pageLabel(name, number)}</b>}
              {scanned && 'Read from a scan, so check the original'}
            </p>
          )}
          <p>{text}</p>
        </section>
      ))}
    </div>
  )
}
