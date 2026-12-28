import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { getDueCards, writeFlashcards, writeQuiz } from '../api/client.ts'
import type { DueCards, Flashcard, QuizQuestion } from '../api/types.ts'
import Flashcards from './Flashcards.tsx'
import QuizPaper from './QuizPaper.tsx'
import DocumentPicker, { chosenFrom } from './shared/DocumentPicker.tsx'
import type { DocumentChoice } from './shared/DocumentPicker.tsx'
import NoDocuments from './shared/NoDocuments.tsx'
import Searching from './shared/Searching.tsx'

interface QuizViewProps extends DocumentChoice {
  onAddDocuments: () => void
}

/** "tomorrow" or "on 5 January" */
function comingDay(iso: string): string {
  const day = new Date(`${iso}T00:00`)
  const tomorrow = new Date()
  tomorrow.setDate(tomorrow.getDate() + 1)
  if (day.toDateString() === tomorrow.toDateString()) return 'tomorrow'
  return `on ${day.toLocaleDateString(undefined, { day: 'numeric', month: 'long' })}`
}

type Made = { questions: QuizQuestion[] } | { cards: Flashcard[] }

export default function QuizView({ documents, chosen, onChoose, onAddDocuments }: QuizViewProps) {
  const [kind, setKind] = useState<'quiz' | 'cards'>('quiz')
  const [count, setCount] = useState(5)
  const [topic, setTopic] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [made, setMade] = useState<Made | null>(null)
  const [due, setDue] = useState<DueCards | null>(null)
  const covered = chosenFrom(documents, chosen)

  // The document list is refreshed regularly, so this also picks up a new day.
  useEffect(() => {
    if (made) {
      setDue(null)
      return
    }
    const controller = new AbortController()
    getDueCards(chosen && chosenFrom(documents, chosen), controller.signal)
      .then(setDue)
      .catch(() => {}) // The app already shows when the server can't be reached.
    return () => controller.abort()
  }, [made, documents, chosen])

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError('')
    const request = { count, topic: topic.trim(), documents: chosen && covered }
    try {
      setMade(
        kind === 'quiz'
          ? { questions: await writeQuiz(request) }
          : { cards: await writeFlashcards(request) },
      )
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not write any questions')
    } finally {
      setBusy(false)
    }
  }

  const startOver = () => setMade(null)
  if (made && 'questions' in made) {
    return <QuizPaper questions={made.questions} documents={documents} onNew={startOver} />
  }
  if (made) return <Flashcards cards={made.cards} documents={documents} onNew={startOver} />
  if (documents.length === 0) return <NoDocuments onAdd={onAddDocuments} />

  return (
    <div className="open-book">
      <div className="text">
        <h1>Test yourself</h1>
        {!busy && due && due.cards.length > 0 && (
          <div className="due">
            <p>
              <b>
                {due.cards.length} {due.cards.length === 1 ? 'flashcard' : 'flashcards'}
              </b>{' '}
              to go over today
            </p>
            <button type="button" className="button" onClick={() => setMade({ cards: due.cards })}>
              Go over {due.cards.length === 1 ? 'it' : 'them'}
            </button>
          </div>
        )}
        {!busy && due?.cards.length === 0 && due.next_due && (
          <p className="quiet">You’re up to date. Your next flashcards come back {comingDay(due.next_due)}.</p>
        )}
        {busy ? (
          <Searching label="Writing questions from your notes…" />
        ) : (
          <form className="setup" onSubmit={handleSubmit}>
            <fieldset aria-label="What to make">
              <label>
                <input type="radio" name="kind" checked={kind === 'quiz'} onChange={() => setKind('quiz')} />
                Quiz
              </label>
              <label>
                <input type="radio" name="kind" checked={kind === 'cards'} onChange={() => setKind('cards')} />
                Flashcards
              </label>
            </fieldset>
            <div className="length">
              <label htmlFor="count">
                <b>{count}</b> {kind === 'quiz' ? 'questions' : 'cards'}
              </label>
              <input
                id="count"
                type="range"
                min={3}
                max={10}
                value={count}
                onChange={(e) => setCount(Number(e.target.value))}
              />
            </div>
            <div className="field">
              <label htmlFor="topic">Topic (optional)</label>
              <input
                id="topic"
                type="text"
                maxLength={200}
                placeholder="Leave empty for a mix"
                value={topic}
                onChange={(e) => setTopic(e.target.value)}
              />
            </div>
            <button className="button" disabled={covered.length === 0}>
              {kind === 'quiz' ? 'Make a quiz' : 'Make flashcards'}
            </button>
            {error && (
              <p className="error" role="alert">
                {error}
              </p>
            )}
          </form>
        )}
      </div>
      <aside>
        <DocumentPicker documents={documents} chosen={chosen} onChoose={onChoose} />
      </aside>
    </div>
  )
}
