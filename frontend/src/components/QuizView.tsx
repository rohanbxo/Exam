import { useState } from 'react'
import type { FormEvent } from 'react'
import { writeFlashcards, writeQuiz } from '../api/client.ts'
import type { Flashcard, QuizQuestion } from '../api/types.ts'
import Flashcards from './Flashcards.tsx'
import QuizPaper from './QuizPaper.tsx'
import DocumentPicker, { chosenFrom } from './shared/DocumentPicker.tsx'
import type { DocumentChoice } from './shared/DocumentPicker.tsx'
import NoDocuments from './shared/NoDocuments.tsx'
import Searching from './shared/Searching.tsx'

interface QuizViewProps extends DocumentChoice {
  onAddDocuments: () => void
}

type Made = { questions: QuizQuestion[] } | { cards: Flashcard[] }

export default function QuizView({ documents, chosen, onChoose, onAddDocuments }: QuizViewProps) {
  const [kind, setKind] = useState<'quiz' | 'cards'>('quiz')
  const [count, setCount] = useState(5)
  const [topic, setTopic] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [made, setMade] = useState<Made | null>(null)
  const covered = chosenFrom(documents, chosen)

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
    <div className="spread">
      <div className="text">
        <h1>Test yourself</h1>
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
