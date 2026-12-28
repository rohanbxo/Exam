import { Suspense, lazy, useEffect, useRef, useState } from 'react'
import { documentFileUrl, getDocumentText, streamExplanation } from '../../api/client.ts'
import type { DocumentText } from '../../api/types.ts'
import { makeId } from '../../context/SessionContext.tsx'
import type { ViewerTarget } from '../../context/ViewerContext.tsx'
import Book, { tint } from '../shared/Book.tsx'
import MarkdownRenderer from '../shared/MarkdownRenderer.tsx'
import { pageLabel } from '../shared/Passages.tsx'
import ReadAloud from '../shared/ReadAloud.tsx'
import Searching from '../shared/Searching.tsx'
import { spokenPage } from '../shared/speech.ts'
import SelectionActions from './SelectionActions.tsx'
import TextPages from './TextPages.tsx'
import { useNotes } from './useNotes.ts'

// Loaded with the first PDF, because the reader is larger than the rest of the app.
const PdfPages = lazy(() => import('./PdfPages.tsx'))

interface Explanation {
  id: string
  quote: string
  page?: number
  text: string
  error?: string
}

interface ViewerProps {
  target: ViewerTarget
  documents: string[]
  onClose: () => void
}

/** A document on its own sheet, with explanations and the reader's own notes in the margin. */
export default function Viewer({ target, documents, onClose }: ViewerProps) {
  const { name, passage } = target
  const dialog = useRef<HTMLDialogElement>(null)
  const requests = useRef<AbortController>(null)
  const [content, setContent] = useState<DocumentText | null>(null)
  const [error, setError] = useState('')
  const [unreadable, setUnreadable] = useState(false)
  const [asText, setAsText] = useState(false)
  const [page, setPage] = useState(target.page)
  const notes = useNotes(name, content?.notes)
  const notepad = useRef<HTMLTextAreaElement>(null)
  const explained = useRef<HTMLDivElement>(null)
  const [explanations, setExplanations] = useState<Explanation[]>([])

  useEffect(() => {
    dialog.current?.showModal()
    const controller = new AbortController()
    requests.current = controller
    getDocumentText(name, controller.signal)
      .then(setContent)
      .catch((err) => {
        if (!controller.signal.aborted) {
          setError(err instanceof Error ? err.message : 'Could not open this document.')
        }
      })
    return () => controller.abort()
  }, [name])

  async function explain(text: string, onPage?: number) {
    const id = makeId()
    const signal = requests.current?.signal
    const update = (change: (item: Explanation) => Partial<Explanation>) =>
      setExplanations((prev) => prev.map((item) => (item.id === id ? { ...item, ...change(item) } : item)))
    setExplanations((prev) => [{ id, quote: text, page: onPage, text: '' }, ...prev])
    explained.current?.scrollIntoView({ block: 'start' })
    explained.current?.scrollTo({ top: 0 })
    try {
      for await (const event of streamExplanation({ document: name, page: onPage, text }, signal)) {
        if (event.type === 'token') update((item) => ({ text: item.text + event.token }))
        else if (event.type === 'error') update(() => ({ error: event.error }))
      }
      update((item) => (item.text || item.error ? {} : { error: 'No explanation came back. Try again.' }))
    } catch {
      update(() => ({ error: 'The explanation was interrupted. Try again.' }))
    }
  }

  function quote(text: string, onPage?: number) {
    const line = `“${text}”${onPage ? ` (${pageLabel(name, onPage).toLowerCase()})` : ''}\n`
    notes.write(notes.text ? `${notes.text.trimEnd()}\n\n${line}` : line)
    // Ready to write a thought under it, once the text is in place.
    requestAnimationFrame(() => {
      const box = notepad.current
      if (!box) return
      box.focus()
      box.setSelectionRange(box.value.length, box.value.length)
      box.scrollTop = box.scrollHeight
    })
  }

  /** From the page on screen to the end. */
  function textFromHere(): string {
    const pages = content?.pages ?? []
    let first = pages.findIndex((p) => p.number !== null && p.number >= (page ?? 1))
    const scroller = dialog.current?.querySelector('.text-pages')
    if (scroller) {
      const top = scroller.getBoundingClientRect().top
      first = Array.from(scroller.children).findIndex((el) => el.getBoundingClientRect().bottom > top + 40)
    }
    return pages
      .slice(Math.max(first, 0))
      .map((p) => spokenPage(p.text))
      .join('\n')
  }

  const hasOriginal = content !== null && content.has_file && !unreadable
  const showOriginal = hasOriginal && !asText
  const isPdf = /\.pdf$/i.test(name)
  const scanned = content?.pages.some((p) => p.scanned)

  return (
    <dialog className={`viewer ${tint(documents, name)}`} ref={dialog} onClose={onClose} aria-label={name}>
      <header className="row">
        <Book name={name} className="" />
        <h2>{name}</h2>
        {content && <ReadAloud getText={textFromHere} />}
        {hasOriginal && (
          <button type="button" className="link" onClick={() => setAsText(!asText)}>
            {asText ? 'Show original' : 'Show as text'}
          </button>
        )}
        <button type="button" className="button" onClick={() => dialog.current?.close()}>
          Close
        </button>
      </header>

      <SelectionActions onExplain={explain} onQuote={quote}>
        {error && (
          <p className="error opening" role="alert">
            {error}
          </p>
        )}
        {!content && !error && <p className="quiet opening">Opening the document…</p>}
        {content && !showOriginal && (
          <TextPages
            name={name}
            pages={content.pages}
            startPage={page}
            passage={page === target.page ? passage : undefined}
          />
        )}
        {showOriginal && !isPdf && (
          <div className="picture">
            <img src={documentFileUrl(name)} alt={name} onError={() => setUnreadable(true)} />
          </div>
        )}
        {showOriginal && isPdf && (
          <Suspense fallback={<p className="quiet opening">Opening the document…</p>}>
            <PdfPages
              url={documentFileUrl(name)}
              startPage={page ?? 1}
              passagePage={target.page}
              passage={passage}
              onPage={setPage}
              onError={() => setUnreadable(true)}
            />
          </Suspense>
        )}
      </SelectionActions>

      <aside>
        <div className="explained" aria-live="polite" ref={explained}>
          {explanations.length === 0 && (
            <div className="hint">
              <h3>Stuck on something?</h3>
              <p>Select the confusing part, then choose “Explain this”. The explanation appears here.</p>
              {scanned && showOriginal && <p>To select from a scanned page, show it as text first.</p>}
            </div>
          )}
          {explanations.map(({ id, quote, page: onPage, text, error: problem }) => (
            <article key={id}>
              <blockquote>{quote}</blockquote>
              {onPage && (
                <p className="where">
                  <b>{pageLabel(name, onPage)}</b>
                </p>
              )}
              {!text && !problem && <Searching label="Working it out…" />}
              {text && <MarkdownRenderer text={text} />}
              {problem && <p className="error">{problem}</p>}
            </article>
          ))}
        </div>
        {content && (
          <div className="notepad">
            <div className="row">
              <label htmlFor="notes">Your notes</label>
              {notes.status === 'failed' ? (
                <span className="error" role="alert">
                  Not saved.{' '}
                  <button type="button" className="link" onClick={notes.saveNow}>
                    Try again
                  </button>
                </span>
              ) : (
                notes.text && <small className="quiet">{notes.status === 'saved' ? 'Saved' : 'Saving…'}</small>
              )}
            </div>
            <textarea
              id="notes"
              ref={notepad}
              maxLength={100_000}
              placeholder="Write your own points here"
              value={notes.text}
              onChange={(e) => notes.write(e.target.value)}
            />
          </div>
        )}
      </aside>
    </dialog>
  )
}
