import { useRef, useState } from 'react'
import type { DragEvent, FormEvent } from 'react'
import { deleteDocument, resetDocuments, scrapeAndIndex, uploadFile } from '../api/client.ts'
import type { StatusDetails } from '../api/types.ts'
import { makeId, useSession } from '../context/SessionContext.tsx'
import { useViewer } from '../context/ViewerContext.tsx'
import Book, { tint } from './shared/Book.tsx'
import Papers from './shared/Papers.tsx'

interface Upload {
  id: string
  file: File
  error?: string
  /** Shown once a document has been added, if part of it couldn't be read. */
  note?: string
}

const TYPED = '.pdf,.docx,.pptx,.txt,.md'
const PHOTOS = '.png,.jpg,.jpeg,.webp'
const CONCURRENCY = 2

const errorText = (err: unknown) => (err instanceof Error ? err.message : 'Something went wrong')

interface DocumentsViewProps {
  documents: string[]
  status: StatusDetails | null
  onChange: () => Promise<void>
}

export default function DocumentsView({ documents, status, onChange }: DocumentsViewProps) {
  const { sessionId } = useSession()
  const limits = status?.visitor_limits
  const web = status?.web_version
  const openDocument = useViewer()
  const [uploads, setUploads] = useState<Upload[]>([])
  const [dragging, setDragging] = useState(false)
  const [url, setUrl] = useState('')
  const [fetching, setFetching] = useState(false)
  const [removing, setRemoving] = useState<string | null>(null)
  const [error, setError] = useState('')
  const fileInput = useRef<HTMLInputElement>(null)

  const setUploadError = (id: string, message?: string) =>
    setUploads((prev) => prev.map((u) => (u.id === id ? { ...u, error: message } : u)))
  const dismiss = (id: string) => setUploads((prev) => prev.filter((u) => u.id !== id))

  async function upload({ id, file }: Upload) {
    setUploadError(id)
    try {
      const { details } = await uploadFile(file)
      await onChange()
      const skipped = details.skipped_pages
      if (skipped) {
        const pages = skipped === 1 ? '1 scanned page was' : `${skipped} scanned pages were`
        setUploads((prev) => prev.map((u) => (u.id === id ? { ...u, note: `Added, but ${pages} left out` } : u)))
      } else {
        dismiss(id)
      }
    } catch (err) {
      setUploadError(id, errorText(err))
    }
  }

  async function addFiles(files: FileList) {
    const added = Array.from(files, (file) => ({ id: makeId(), file }))
    setUploads((prev) => [...prev, ...added])
    const queue = [...added]
    const worker = async () => {
      for (let next = queue.shift(); next; next = queue.shift()) await upload(next)
    }
    await Promise.all(Array.from({ length: CONCURRENCY }, worker))
  }

  function handleDrag(e: DragEvent) {
    e.preventDefault()
    setDragging(e.type === 'dragover')
    if (e.type === 'drop') addFiles(e.dataTransfer.files)
  }

  async function handleFetch(e: FormEvent) {
    e.preventDefault()
    setFetching(true)
    setError('')
    try {
      await scrapeAndIndex({ url: url.trim(), session_id: sessionId })
      setUrl('')
      await onChange()
    } catch (err) {
      setError(errorText(err))
    } finally {
      setFetching(false)
    }
  }

  async function remove(name: string, request: () => Promise<unknown>) {
    setRemoving(name)
    setError('')
    try {
      await request()
      await onChange()
    } catch (err) {
      setError(errorText(err))
    } finally {
      setRemoving(null)
    }
  }

  function handleReset() {
    if (!window.confirm('Remove all documents? This cannot be undone.')) return
    remove('', resetDocuments)
  }

  return (
    <div className="documents">
      <div className="add">
        <div
          className={dragging ? 'drop dragging' : 'drop'}
          onDragOver={handleDrag}
          onDragLeave={handleDrag}
          onDrop={handleDrag}
        >
          <Papers />
          <h1>Drop your notes here</h1>
          <p>
            {web ? 'PDF, Word, PowerPoint or text' : 'PDF, Word, PowerPoint, text or photos of your notes'}, up to{' '}
            {status?.max_file_mb ?? 20} MB each
          </p>
          {web && <p>This simple version can’t read scans or photos.</p>}
          <button type="button" className="button" onClick={() => fileInput.current?.click()}>
            Choose files
          </button>
          <input
            ref={fileInput}
            type="file"
            accept={web ? TYPED : `${TYPED},${PHOTOS}`}
            multiple
            hidden
            onChange={(e) => {
              if (e.target.files) addFiles(e.target.files)
              e.target.value = ''
            }}
          />
        </div>

        <form className="field" onSubmit={handleFetch}>
          <label htmlFor="url">Or add a web page</label>
          <div className="row">
            <input
              id="url"
              type="url"
              placeholder="https://"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              required
            />
            <button className="button" disabled={fetching}>
              {fetching ? 'Reading…' : 'Add page'}
            </button>
          </div>
        </form>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </div>

      <div className="shelf">
        <div className="row">
          <h2>Your documents</h2>
          {documents.length > 0 && (
            <button type="button" className="link" onClick={handleReset} disabled={removing !== null}>
              Remove all
            </button>
          )}
        </div>
        {limits && (
          <p className="quiet">
            {web
              ? `Other visitors can’t see these. Inkling forgets them, and your chats, once nobody has used it for about 15 minutes. You can add ${limits.documents} documents. Cloudflare and Groq process their text, so don’t add anything private.`
              : `Other visitors can’t see these. Only this browser can open them, so clearing its cookies loses them for good. You can keep ${limits.documents} documents, and they’re removed after ${limits.unused_days} days without a visit.`}
          </p>
        )}
        {documents.length + uploads.length === 0 && <p className="quiet">Nothing here yet.</p>}
        <ul aria-live="polite">
          {uploads.map((item) => (
            <li key={item.id} className={item.error || item.note ? undefined : 'loading'}>
              <Book name={item.file.name} className="" />
              <span>
                {item.file.name}
                <small className={item.error ? 'error' : 'quiet'}>{item.error ?? item.note ?? 'Reading and indexing…'}</small>
              </span>
              {(item.error || item.note) && (
                <>
                  {item.error && (
                    <button type="button" className="link" onClick={() => upload(item)}>
                      Retry
                    </button>
                  )}
                  <button type="button" className="link" onClick={() => dismiss(item.id)}>
                    Dismiss
                  </button>
                </>
              )}
            </li>
          ))}
          {documents.map((name) => (
            <li key={name}>
              <Book name={name} className={tint(documents, name)} />
              <span>{name}</span>
              <button
                type="button"
                className="link open"
                aria-label={`Open ${name}`}
                onClick={() => openDocument({ name })}
              >
                Open
              </button>
              <button
                type="button"
                className="link"
                aria-label={`Remove ${name}`}
                disabled={removing !== null}
                onClick={() => remove(name, () => deleteDocument(name))}
              >
                {removing === name ? 'Removing…' : 'Remove'}
              </button>
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}
