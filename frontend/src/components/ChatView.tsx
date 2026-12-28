import { useEffect, useRef, useState } from 'react'
import type { FormEvent, KeyboardEvent } from 'react'
import { streamQuery } from '../api/client.ts'
import type { SourceInfo } from '../api/types.ts'
import { makeId, useSession } from '../context/SessionContext.tsx'
import type { ChatMessage, MessageStatus } from '../context/SessionContext.tsx'
import MarkdownRenderer from './shared/MarkdownRenderer.tsx'
import NoDocuments from './shared/NoDocuments.tsx'

// The backend trims each passage to this many characters.
const PASSAGE_LENGTH = 300

function newMessage(role: ChatMessage['role'], content: string, status: MessageStatus): ChatMessage {
  return { id: makeId(), role, content, sources: null, status, createdAt: new Date().toISOString() }
}

function Passages({ sources }: { sources: SourceInfo[] }) {
  return (
    <>
      <h3>Passages used</h3>
      <ol>
        {sources.map((source, i) => (
          <li key={i}>
            <details>
              <summary>
                <b>{source.file_name}</b>
                <span className="excerpt">
                  {source.text}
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

interface ChatViewProps {
  documents: string[]
  model?: string
  onAddDocuments: () => void
}

export default function ChatView({ documents, model, onAddDocuments }: ChatViewProps) {
  const { sessionId, messages, loadHistory, appendMessage, updateLastMessage, isLoadingHistory } =
    useSession()
  const [question, setQuestion] = useState('')
  const [isStreaming, setIsStreaming] = useState(false)
  const abortController = useRef<AbortController | null>(null)
  const lastQuestion = useRef<HTMLElement>(null)

  useEffect(() => {
    loadHistory()
  }, [loadHistory])

  // Put a new question at the top, so its answer is read from the start.
  useEffect(() => {
    lastQuestion.current?.scrollIntoView()
  }, [messages.length])

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    const trimmed = question.trim()
    if (!trimmed || isStreaming) return

    appendMessage(newMessage('user', trimmed, 'done'))
    appendMessage(newMessage('assistant', '', 'pending'))
    setQuestion('')
    setIsStreaming(true)
    const controller = new AbortController()
    abortController.current = controller
    const fail = (error: string) =>
      updateLastMessage((msg) => ({
        ...msg,
        status: 'error',
        content: [msg.content, error].filter(Boolean).join('\n\n'),
      }))

    try {
      for await (const event of streamQuery(trimmed, sessionId, controller.signal)) {
        if (event.type === 'token') {
          updateLastMessage((msg) => ({ ...msg, content: msg.content + event.token, status: 'streaming' }))
        } else if (event.type === 'final') {
          updateLastMessage((msg) => ({ ...msg, content: event.answer, sources: event.sources, status: 'done' }))
        } else if (event.type === 'error') {
          fail(event.error)
        }
      }
    } catch (err) {
      if (controller.signal.aborted) {
        updateLastMessage((msg) => ({ ...msg, status: 'done', content: msg.content || 'Stopped.' }))
      } else {
        fail(err instanceof Error ? err.message : 'The answer was interrupted')
      }
    } finally {
      setIsStreaming(false)
      abortController.current = null
    }
  }

  function handleKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      e.currentTarget.form?.requestSubmit()
    }
  }

  if (documents.length === 0 && messages.length === 0) {
    return isLoadingHistory ? null : <NoDocuments onAdd={onAddDocuments} />
  }

  return (
    <div className="chat">
      {messages.length === 0 && !isLoadingHistory && (
        <div className="spread">
          <div className="text">
            <h1>Ask about your documents</h1>
            <p>The passages behind each answer appear beside it, so you can check them.</p>
          </div>
          <aside>
            <h3>Ready to search</h3>
            <ul className="names">
              {documents.map((name) => (
                <li key={name}>{name}</li>
              ))}
            </ul>
          </aside>
        </div>
      )}

      {messages.map((msg, i) => {
        if (msg.role === 'assistant') return null
        const answer = messages[i + 1]?.role === 'assistant' ? messages[i + 1] : undefined
        return (
          <article className="spread" key={msg.id} ref={lastQuestion}>
            <div className="text">
              <h2 className="question">
                <mark>{msg.content}</mark>
              </h2>
              {answer?.status === 'pending' && <p className="quiet">Searching your documents…</p>}
              {answer && (
                <div className={answer.status === 'error' ? 'error' : undefined}>
                  <MarkdownRenderer text={answer.content} />
                </div>
              )}
            </div>
            <aside>{answer?.sources?.length ? <Passages sources={answer.sources} /> : null}</aside>
          </article>
        )
      })}

      <form className="composer" onSubmit={handleSubmit}>
        <div className="row">
          <textarea
            aria-label="Your question"
            placeholder="Ask a question"
            rows={1}
            maxLength={2000}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={handleKeyDown}
          />
          {isStreaming ? (
            <button type="button" className="button" onClick={() => abortController.current?.abort()}>
              Stop
            </button>
          ) : (
            <button className="button" disabled={!question.trim()}>
              Ask
            </button>
          )}
        </div>
        <small className="quiet">
          Searching {documents.length} {documents.length === 1 ? 'document' : 'documents'}
          {model && `, answered by ${model}`}
        </small>
      </form>
    </div>
  )
}
