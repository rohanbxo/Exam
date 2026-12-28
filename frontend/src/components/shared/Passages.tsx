import type { SourceInfo } from '../../api/types.ts'
import { useViewer } from '../../context/ViewerContext.tsx'
import { tint } from './Book.tsx'

// The backend trims each passage to this many characters.
const PASSAGE_LENGTH = 300

const COMMON_WORDS = new Set(
  'about and are between can could did does for from has have how into its tell that the their them there these they this was were what when where which why will with would you your'.split(' '),
)

/** Marks the question's own words inside a passage. */
function Highlighted({ text, question }: { text: string; question: string }) {
  const words = (question.toLowerCase().match(/[\p{L}\d]{3,}/gu) ?? []).filter((w) => !COMMON_WORDS.has(w))
  if (words.length === 0) return text
  const pattern = new RegExp(`(?<![\\p{L}\\d])((?:${words.join('|')})[\\p{L}\\d]*)`, 'giu')
  return text.split(pattern).map((part, i) => (i % 2 ? <mark key={i}>{part}</mark> : part))
}

export const pageLabel = (name: string, page: number) => `${/\.pptx$/i.test(name) ? 'Slide' : 'Page'} ${page}`

interface PassagesProps {
  sources: SourceInfo[]
  question: string
  documents: string[]
  heading?: string
}

/** Passages from the documents. Clicking one opens its document at that place. */
export default function Passages({ sources, question, documents, heading = 'Passages used' }: PassagesProps) {
  const openDocument = useViewer()
  return (
    <>
      <h3>{heading}</h3>
      <ol>
        {sources.map((source, i) => {
          const { file_name: name, page, scanned, text, score } = source
          const canOpen = documents.includes(name)
          const content = (
            <>
              <b>{name}</b>
              {(page || scanned) && (
                <span className="where">
                  {page && <b>{pageLabel(name, page)}</b>}
                  {scanned && 'Read from a scan, so check the original'}
                </span>
              )}
              <span className="excerpt">
                <Highlighted text={text} question={question} />
                {text.length >= PASSAGE_LENGTH && '…'}
              </span>
              <small>
                {canOpen && <u>Open here</u>}
                {score != null && ` Relevance ${score.toFixed(2)}`}
              </small>
            </>
          )
          return (
            <li key={i} className={tint(documents, name)}>
              {canOpen ? (
                <button
                  type="button"
                  className="passage"
                  onClick={() => openDocument({ name, page: page ?? undefined, passage: text })}
                >
                  {content}
                </button>
              ) : (
                <div className="passage">{content}</div>
              )}
            </li>
          )
        })}
      </ol>
    </>
  )
}
