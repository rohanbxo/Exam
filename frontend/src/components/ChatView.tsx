import { useEffect, useRef, useState } from 'react'
import type { FormEvent, KeyboardEvent } from 'react'
import { deleteSession, streamQuery } from '../api/client.ts'
import { makeId, useSession } from '../context/SessionContext.tsx'
import type { ChatMessage, MessageStatus } from '../context/SessionContext.tsx'
import DocumentPicker, { chosenFrom } from './shared/DocumentPicker.tsx'
import type { DocumentChoice } from './shared/DocumentPicker.tsx'
import MarkdownRenderer from './shared/MarkdownRenderer.tsx'
import PastChats from './PastChats.tsx'
import NoDocuments from './shared/NoDocuments.tsx'
import Papers from './shared/Papers.tsx'
import Passages from './shared/Passages.tsx'
import ReadAloud from './shared/ReadAloud.tsx'
import Searching from './shared/Searching.tsx'
import { spokenMarkdown } from './shared/speech.ts'

function newMessage(role: ChatMessage['role'], content: string, status: MessageStatus): ChatMessage {
  return { id: makeId(), role, content, sources: null, status, createdAt: new Date().toISOString() }
}

function countLabel(searched: string[], documents: string[]): string {
  if (searched.length < documents.length) return `${searched.length} of ${documents.length} documents`
  return documents.length === 1 ? '1 document' : `${documents.length} documents`
}

interface ChatViewProps extends DocumentChoice {
  model?: string
  onAddDocuments: () => void
}

export default function ChatView({ documents, chosen, onChoose, model, onAddDocuments }: ChatViewProps) {
  const {
    sessionId,
    messages,
    loadHistory,
    appendMessage,
    updateLastMessage,
    isLoadingHistory,
    switchSession,
  } = useSession()
  const [showPast, setShowPast] = useState(false)
  const [clearError, setClearError] = useState('')
  const [question, setQuestion] = useState('')
  const [isStreaming, setIsStreaming] = useState(false)
  const [choosing, setChoosing] = useState(false)
  const searched = chosenFrom(documents, chosen)
  const abortController = useRef<AbortController | null>(null)
  const nothingChosen = documents.length > 0 && searched.length === 0
  const lastQuestion = useRef<HTMLElement>(null)

  useEffect(() => {
    loadHistory()
  }, [loadHistory])

  // Put a new question at the top, so its answer is read from the start.
  useEffect(() => {
    lastQuestion.current?.scrollIntoView()
  }, [messages.length, showPast])

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    const trimmed = question.trim()
    if (!trimmed || isStreaming || nothingChosen) return

    appendMessage(newMessage('user', trimmed, 'done'))
    appendMessage(newMessage('assistant', '', 'pending'))
    setQuestion('')
    setChoosing(false)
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
      for await (const event of streamQuery(trimmed, sessionId, chosen && searched, controller.signal)) {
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

  function openChat(id: string) {
    if (id !== sessionId) switchSession(id)
    setShowPast(false)
  }

  async function clearChat() {
    if (!window.confirm('Clear this chat? Its messages are deleted for good.')) return
    setClearError('')
    try {
      await deleteSession(sessionId)
      switchSession(makeId())
    } catch {
      setClearError('Could not clear this chat.')
    }
  }

  // Leaving mid-answer would lose it, because the server saves an answer once it is complete.
  const bar = (
    <div className="bar">
      {clearError && (
        <span className="error" role="alert">
          {clearError}
        </span>
      )}
      <button type="button" className="link" disabled={isStreaming} onClick={() => setShowPast(!showPast)}>
        {showPast ? 'Back to chat' : 'Past chats'}
      </button>
      {!showPast && messages.length > 0 && (
        <button type="button" className="link" disabled={isStreaming} onClick={clearChat}>
          Clear chat
        </button>
      )}
      <button type="button" className="button" disabled={isStreaming} onClick={() => openChat(makeId())}>
        New chat
      </button>
    </div>
  )

  if (showPast) {
    return (
      <div className="chat">
        {bar}
        <PastChats currentId={sessionId} onOpen={openChat} onDeleteCurrent={() => switchSession(makeId())} />
      </div>
    )
  }

  if (documents.length === 0 && messages.length === 0) {
    return (
      <div className="chat">
        {bar}
        {!isLoadingHistory && <NoDocuments onAdd={onAddDocuments} />}
      </div>
    )
  }

  return (
    <div className="chat">
      {bar}
      {messages.length === 0 && !isLoadingHistory && (
        <div className="open-book">
          <div className="text">
            <h1>Ask about your documents</h1>
            <p>The passages behind each answer appear beside it, so you can check them.</p>
            <Papers />
          </div>
          <aside>
            <DocumentPicker documents={documents} chosen={chosen} onChoose={onChoose} />
          </aside>
        </div>
      )}

      {messages.map((msg, i) => {
        if (msg.role === 'assistant') return null
        const answer = messages[i + 1]?.role === 'assistant' ? messages[i + 1] : undefined
        return (
          <article className="open-book" key={msg.id} ref={lastQuestion}>
            <div className="text">
              <h2 className={answer?.status === 'pending' ? 'question new' : 'question'}>
                <mark>{msg.content}</mark>
              </h2>
              {answer?.status === 'pending' && <Searching label="Searching your documents…" />}
              {!answer && <p className="quiet">This question has no saved answer. Ask it again to get one.</p>}
              {answer && (
                <div className={answer.status === 'error' ? 'error' : undefined}>
                  <MarkdownRenderer text={answer.content} writing={answer.status === 'streaming'} />
                </div>
              )}
              {answer?.status === 'done' && <ReadAloud getText={() => spokenMarkdown(answer.content)} />}
            </div>
            <aside>{answer?.sources?.length ? (
                <Passages sources={answer.sources} question={msg.content} documents={documents} />
              ) : null}</aside>
          </article>
        )
      })}

      <form className="composer" onSubmit={handleSubmit}>
        {choosing && messages.length > 0 && (
          <DocumentPicker documents={documents} chosen={chosen} onChoose={onChoose} />
        )}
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
            <button className="button" disabled={!question.trim() || nothingChosen}>
              Ask
            </button>
          )}
        </div>
        {documents.length > 0 && (
          <small className="quiet">
            {nothingChosen ? 'Tick at least one document to ask about' : `Searching ${countLabel(searched, documents)}`}
            {model && !nothingChosen && `, answered by ${model}`}
            {messages.length > 0 && (
              <button
                type="button"
                className="link"
                aria-expanded={choosing}
                onClick={() => setChoosing(!choosing)}
              >
                {choosing ? 'Done choosing' : 'Choose documents'}
              </button>
            )}
          </small>
        )}
      </form>
    </div>
  )
}
