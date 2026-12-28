import { Suspense, lazy, useEffect, useRef, useState } from 'react'
import { documentFileUrl, getDocumentText, streamExplanation } from '../../api/client.ts'
import type { DocumentText } from '../../api/types.ts'
import { makeId } from '../../context/SessionContext.tsx'
import type { ViewerTarget } from '../../context/ViewerContext.tsx'
import Book, { tint } from '../shared/Book.tsx'
import MarkdownRenderer from '../shared/MarkdownRenderer.tsx'
import { pageLabel } from '../shared/Passages.tsx'
import Searching from '../shared/Searching.tsx'
import ExplainSelection from './ExplainSelection.tsx'
import TextPages from './TextPages.tsx'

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

/** A document on its own sheet, with explanations of what is selected in the margin. */
export default function Viewer({ target, documents, onClose }: ViewerProps) {
  const { name, passage } = target
  const dialog = useRef<HTMLDialogElement>(null)
  const requests = useRef<AbortController>(null)
  const [content, setContent] = useState<DocumentText | null>(null)
  const [error, setError] = useState('')
  const [unreadable, setUnreadable] = useState(false)
  const [asText, setAsText] = useState(false)
  const [page, setPage] = useState(target.page)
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

  const hasOriginal = content !== null && content.has_file && !unreadable
  const showOriginal = hasOriginal && !asText
  const isPdf = /\.pdf$/i.test(name)
  const scanned = content?.pages.some((p) => p.scanned)

  return (
    <dialog className={`viewer ${tint(documents, name)}`} ref={dialog} onClose={onClose} aria-label={name}>
      <header className="row">
        <Book name={name} className="" />
        <h2>{name}</h2>
        {hasOriginal && (
          <button type="button" className="link" onClick={() => setAsText(!asText)}>
            {asText ? 'Show original' : 'Show as text'}
          </button>
        )}
        <button type="button" className="button" onClick={() => dialog.current?.close()}>
          Close
        </button>
      </header>

      <ExplainSelection onExplain={explain}>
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
      </ExplainSelection>

      <aside aria-live="polite">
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
      </aside>
    </dialog>
  )
}
