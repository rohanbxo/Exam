import type { SourceInfo } from '../../api/types.ts'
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

const pageLabel = ({ file_name, page }: SourceInfo) =>
  `${/\.pptx$/i.test(file_name) ? 'Slide' : 'Page'} ${page}`

interface PassagesProps {
  sources: SourceInfo[]
  question: string
  documents: string[]
  heading?: string
}

export default function Passages({ sources, question, documents, heading = 'Passages used' }: PassagesProps) {
  return (
    <>
      <h3>{heading}</h3>
      <ol>
        {sources.map((source, i) => (
          <li key={i} className={tint(documents, source.file_name)}>
            <details>
              <summary>
                <b>{source.file_name}</b>
                {(source.page || source.scanned) && (
                  <span className="where">
                    {source.page && <b>{pageLabel(source)}</b>}
                    {source.scanned && 'Read from a scan, so check the original'}
                  </span>
                )}
                <span className="excerpt">
                  <Highlighted text={source.text} question={question} />
                  {source.text.length >= PASSAGE_LENGTH && '…'}
                </span>
                {source.score != null && <small>Relevance {source.score.toFixed(2)}</small>}
              </summary>
            </details>
          </li>
        ))}
      </ol>
    </>
  )
}
