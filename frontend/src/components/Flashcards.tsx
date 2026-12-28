import { useState } from 'react'
import type { Flashcard } from '../api/types.ts'
import Passages from './shared/Passages.tsx'

interface FlashcardsProps {
  cards: Flashcard[]
  documents: string[]
  onNew: () => void
}

/** One card at a time. The cards you didn't know can be gone through again. */
export default function Flashcards({ cards: all, documents, onNew }: FlashcardsProps) {
  const [cards, setCards] = useState(all)
  const [index, setIndex] = useState(0)
  const [turned, setTurned] = useState(false)
  const [missed, setMissed] = useState<Flashcard[]>([])
  const card = cards[index]

  function next(knewIt: boolean) {
    if (!knewIt && card) setMissed([...missed, card])
    setTurned(false)
    setIndex(index + 1)
  }

  function start(deck: Flashcard[]) {
    setCards(deck)
    setIndex(0)
    setMissed([])
  }

  if (!card) {
    return (
      <div className="spread">
        <div className="text">
          <div className="result" role="status">
            <h1 className="score">
              {cards.length - missed.length}/{cards.length}
            </h1>
            <p>{missed.length ? 'Go through the ones you missed once more.' : 'You knew them all.'}</p>
          </div>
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
    <div className="spread">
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
              <button type="button" className="button" onClick={() => next(true)}>
                I knew it
              </button>
              <button type="button" className="button" onClick={() => next(false)}>
                I didn’t know it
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
        </div>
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
