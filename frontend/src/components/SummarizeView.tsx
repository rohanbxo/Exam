import { useState } from 'react'
import type { FormEvent } from 'react'
import { summarize } from '../api/client.ts'
import type { SummarizeResponse } from '../api/types.ts'
import BookList from './shared/BookList.tsx'
import DocumentPicker, { chosenFrom } from './shared/DocumentPicker.tsx'
import type { DocumentChoice } from './shared/DocumentPicker.tsx'
import MarkdownRenderer from './shared/MarkdownRenderer.tsx'
import NoDocuments from './shared/NoDocuments.tsx'
import Searching from './shared/Searching.tsx'

interface SummarizeViewProps extends DocumentChoice {
  onAddDocuments: () => void
}

export default function SummarizeView({ documents, chosen, onChoose, onAddDocuments }: SummarizeViewProps) {
  const [maxLength, setMaxLength] = useState(500)
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<SummarizeResponse | null>(null)
  const [error, setError] = useState('')
  const covered = chosenFrom(documents, chosen)

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      setResult(await summarize({ max_length: maxLength, documents: chosen && covered }))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Summarization failed')
    } finally {
      setBusy(false)
    }
  }

  if (documents.length === 0 && !result) return <NoDocuments onAdd={onAddDocuments} />

  return (
    <div className="open-book">
      <div className="text">
        <h1>{covered.length === documents.length ? 'Summarize everything' : 'Summarize what you choose'}</h1>
        <form className="length" onSubmit={handleSubmit}>
          <label htmlFor="length">
            About <b>{maxLength}</b> words
          </label>
          <input
            id="length"
            type="range"
            min={100}
            max={2000}
            step={100}
            value={maxLength}
            onChange={(e) => setMaxLength(Number(e.target.value))}
          />
          <button className="button" disabled={busy || covered.length === 0}>
            {busy ? 'Summarizing…' : result ? 'Summarize again' : 'Summarize'}
          </button>
        </form>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        {busy && <Searching label="Reading everything you added…" />}
        {result && !busy && <MarkdownRenderer text={result.summary} />}
      </div>
      <aside>
        {result && (
          <>
            <h3>{result.word_count} words from</h3>
            <BookList names={result.source_documents} documents={documents} />
          </>
        )}
        <DocumentPicker documents={documents} chosen={chosen} onChoose={onChoose} />
      </aside>
    </div>
  )
}
