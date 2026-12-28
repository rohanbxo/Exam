import { useRef, useState } from 'react'
import { deleteCard, reviewCard } from '../api/client.ts'
import type { Flashcard } from '../api/types.ts'
import Passages from './shared/Passages.tsx'

interface FlashcardsProps {
  cards: Flashcard[]
  documents: string[]
  onNew: () => void
}

/** One card at a time. Each answer decides when the card comes back. */
export default function Flashcards({ cards: all, documents, onNew: onLeave }: FlashcardsProps) {
  const [cards, setCards] = useState(all)
  const [index, setIndex] = useState(0)
  const [turned, setTurned] = useState(false)
  const [missed, setMissed] = useState<Flashcard[]>([])
  const [error, setError] = useState('')
  const saving = useRef<Promise<void>>(undefined)
  const card = cards[index]

  // Today's list is counted on the next screen, so the last answer has to be in it.
  async function onNew() {
    await saving.current
    onLeave()
  }

  function answer(answered: Flashcard, knew: boolean) {
    setError('')
    saving.current = reviewCard(answered.id, knew).catch(() => setError('Your last answer wasn’t saved.'))
    // A missed card starts over, so it next waits one day.
    if (!knew) setMissed([...missed, { ...answered, gap_days: 1 }])
    setTurned(false)
    setIndex(index + 1)
  }

  async function remove({ id }: Flashcard) {
    if (!window.confirm('Delete this card? It won’t come back.')) return
    try {
      await deleteCard(id)
      setCards(cards.filter((c) => c.id !== id))
      setTurned(false)
    } catch {
      setError('Could not delete that card.')
    }
  }

  const problem = error && (
    <p className="error" role="alert">
      {error}
    </p>
  )

  function start(deck: Flashcard[]) {
    setCards(deck)
    setIndex(0)
    setMissed([])
  }

  if (!card) {
    return (
      <div className="open-book">
        <div className="text">
          <div className="result" role="status">
            <h1 className="score">
              {cards.length - missed.length}/{cards.length}
            </h1>
            <p>
              {missed.length
                ? 'The ones you missed stay on today’s list. Go over them once more.'
                : 'You knew them all. Each one comes back later, just before you’d forget it.'}
            </p>
          </div>
          {problem}
          <div className="actions">
            {missed.length > 0 && (
              <button type="button" className="button" onClick={() => start(missed)}>
                Repeat the missed cards
              </button>
            )}
            <button type="button" className={missed.length ? 'link' : 'button'} onClick={onNew}>
              New cards
            </button>
          </div>
        </div>
        <aside />
      </div>
    )
  }

  return (
    <div className="open-book">
      <div className="text">
        <p className="quiet">
          Card {index + 1} of {cards.length}
        </p>
        <button
          type="button"
          key={`${index}${turned}`}
          className={turned ? 'card back' : 'card'}
          autoFocus={index > 0 || turned}
          onClick={() => setTurned(!turned)}
        >
          {turned ? card.back : card.front}
        </button>
        <div className="actions">
          {turned ? (
            <>
              <button type="button" className="button" onClick={() => answer(card, true)}>
                I knew it <small>back in {card.gap_days === 1 ? '1 day' : `${card.gap_days} days`}</small>
              </button>
              <button type="button" className="button" onClick={() => answer(card, false)}>
                I didn’t know it <small>back today</small>
              </button>
            </>
          ) : (
            <button type="button" className="button" onClick={() => setTurned(true)}>
              Turn over
            </button>
          )}
          <button type="button" className="link" onClick={onNew}>
            Stop
          </button>
          {turned && (
            <button type="button" className="link" onClick={() => remove(card)}>
              Delete card
            </button>
          )}
        </div>
        {problem}
      </div>
      <aside>
        {turned && (
          <Passages
            heading="From your notes"
            sources={[card.source]}
            question={`${card.front} ${card.back}`}
            documents={documents}
          />
        )}
      </aside>
    </div>
  )
}
