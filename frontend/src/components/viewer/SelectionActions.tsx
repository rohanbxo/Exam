import { useCallback, useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'

const LONGEST = 2000 // characters, the server's limit
const SETTLE_MS = 200

interface Selected {
  text: string
  page?: number
  left: number
  top: number
}

function readSelection(area: HTMLElement): Selected | null {
  const selection = window.getSelection()
  if (!selection?.rangeCount || selection.isCollapsed) return null
  const range = selection.getRangeAt(0)
  // PDFs often print "fi" and similar pairs as one character.
  const text = selection
    .toString()
    .replace(/[\uFB00-\uFB06]/g, (pair) => pair.normalize('NFKC'))
    .replace(/\s+/g, ' ')
    .trim()
  const end = Array.from(range.getClientRects()).findLast((rect) => rect.width > 0)
  if (!text || !end || !area.contains(range.commonAncestorContainer)) return null
  const page = range.startContainer.parentElement?.closest<HTMLElement>('[data-page-number]')
  return {
    text,
    page: page ? Number(page.dataset.pageNumber) : undefined,
    left: Math.max(8, Math.min(end.right - 60, window.innerWidth - 270)),
    top: end.bottom + 64 > window.innerHeight ? end.top - 52 : end.bottom + 8,
  }
}

interface SelectionActionsProps {
  onExplain: (text: string, page?: number) => void
  onQuote: (text: string, page?: number) => void
  children: ReactNode
}

/** Offers to explain whatever is selected inside it, or to copy it into the notes. */
export default function SelectionActions({ onExplain, onQuote, children }: SelectionActionsProps) {
  const area = useRef<HTMLDivElement>(null)
  const timer = useRef<number>(undefined)
  const [selected, setSelected] = useState<Selected | null>(null)

  // The button waits until the selection stops changing.
  const update = useCallback(() => {
    setSelected(null)
    clearTimeout(timer.current)
    timer.current = window.setTimeout(() => {
      if (area.current) setSelected(readSelection(area.current))
    }, SETTLE_MS)
  }, [])

  useEffect(() => {
    document.addEventListener('selectionchange', update)
    return () => {
      document.removeEventListener('selectionchange', update)
      clearTimeout(timer.current)
    }
  }, [update])

  function act(action: (text: string, page?: number) => void) {
    if (!selected) return
    // Done with it, so that the next selection can start on the same line.
    window.getSelection()?.removeAllRanges()
    setSelected(null)
    action(selected.text, selected.page)
  }

  const tooLong = selected !== null && selected.text.length > LONGEST
  return (
    <div className="viewer-document" ref={area} onScrollCapture={update}>
      {children}
      {selected && (
        <div
          className="selection-actions"
          style={{ left: selected.left, top: selected.top }}
          // Keep the text selected while a button is pressed.
          onPointerDown={(e) => e.preventDefault()}
          onMouseDown={(e) => e.preventDefault()}
        >
          <button type="button" className="button" disabled={tooLong} onClick={() => act(onExplain)}>
            {tooLong ? 'Select less to explain' : 'Explain this'}
          </button>
          <button type="button" className="button" onClick={() => act(onQuote)}>
            Add to notes
          </button>
        </div>
      )}
    </div>
  )
}
