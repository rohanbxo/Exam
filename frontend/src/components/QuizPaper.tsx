import { useRef, useState } from 'react'
import type { FormEvent } from 'react'
import type { QuizQuestion } from '../api/types.ts'
import Passages from './shared/Passages.tsx'

interface QuizPaperProps {
  questions: QuizQuestion[]
  documents: string[]
  onNew: () => void
}

/** "1, 3 and 4" */
const inWords = (numbers: number[]) => numbers.join(', ').replace(/, (\d+)$/, ' and $1')

function comment(wrong: number[]): string {
  if (wrong.length === 0) return 'All correct. Well done.'
  return `Look again at ${wrong.length === 1 ? 'question' : 'questions'} ${inWords(wrong)}.`
}

/** A quiz as an exam paper: answer everything, then have it marked. */
export default function QuizPaper({ questions: all, documents, onNew }: QuizPaperProps) {
  const [questions, setQuestions] = useState(all)
  const [picked, setPicked] = useState<Record<number, number>>({})
  const [marked, setMarked] = useState(false)
  const top = useRef<HTMLFormElement>(null)

  const left = questions.length - Object.keys(picked).length
  const mistakes = questions.filter((q, i) => picked[i] !== q.answer)
  const wrongNumbers = questions.flatMap((q, i) => (picked[i] !== q.answer ? [i + 1] : []))

  function mark(e: FormEvent) {
    e.preventDefault()
    setMarked(true)
    top.current?.scrollIntoView()
  }

  function retry(next: QuizQuestion[]) {
    setQuestions(next)
    setPicked({})
    setMarked(false)
    top.current?.scrollIntoView()
  }

  return (
    <form className="paper" onSubmit={mark} ref={top}>
      {marked && (
        <div className="open-book">
          <div className="text">
            <div className="result" role="status">
              <h1 className="score">
                {questions.length - mistakes.length}/{questions.length}
              </h1>
              <p>{comment(wrongNumbers)}</p>
            </div>
            <div className="actions">
              {mistakes.length > 0 && (
                <button type="button" className="button" onClick={() => retry(mistakes)}>
                  Try the wrong ones again
                </button>
              )}
              <button type="button" className={mistakes.length ? 'link' : 'button'} onClick={onNew}>
                New quiz
              </button>
            </div>
          </div>
          <aside />
        </div>
      )}

      {questions.map((q, i) => (
        <article className="open-book" key={q.question}>
          <div className="text">
            <h2 id={`q${i}`}>{q.question}</h2>
            <div className="options" role="radiogroup" aria-labelledby={`q${i}`}>
              {q.options.map((option, n) => {
                const correct = marked && n === q.answer
                const mistake = marked && n === picked[i] && !correct
                return (
                  <label key={option} className={correct ? 'correct' : mistake ? 'mistake' : undefined}>
                    <input
                      type="radio"
                      name={`q${i}`}
                      checked={picked[i] === n}
                      disabled={marked}
                      onChange={() => setPicked({ ...picked, [i]: n })}
                    />
                    <span>{option}</span>
                    {correct && <small>Correct answer</small>}
                    {mistake && <small>Your answer</small>}
                  </label>
                )
              })}
            </div>
            {marked && (
              <p className={picked[i] === q.answer ? 'verdict right' : 'verdict'}>
                <b>{picked[i] === undefined ? 'Not answered.' : picked[i] === q.answer ? 'Right.' : 'Wrong.'}</b>{' '}
                {q.explanation}
              </p>
            )}
          </div>
          <aside>
            {marked && (
              <Passages
                heading="From your notes"
                sources={[q.source]}
                question={`${q.question} ${q.options[q.answer]}`}
                documents={documents}
              />
            )}
          </aside>
        </article>
      ))}

      {!marked && (
        <div className="composer">
          <div className="row">
            <button className="button" disabled={left === questions.length}>
              Mark my answers
            </button>
            <button type="button" className="link" onClick={onNew}>
              Give up
            </button>
            <small className="quiet">{left ? `${left} left to answer` : 'All answered'}</small>
          </div>
        </div>
      )}
    </form>
  )
}
