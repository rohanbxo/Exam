import type {
  UploadResponse,
  ScrapeAndIndexRequest,
  ScrapeAndIndexResponse,
  DeleteDocumentResponse,
  DocumentText,
  ExplainRequest,
  StreamQueryRequest,
  QueryRequest,
  QueryResponse,
  SummarizeRequest,
  SummarizeResponse,
  QuizRequest,
  QuizQuestion,
  Flashcard,
  DueCards,
  ResetResponse,
  StatusResponse,
  SessionSummary,
  SessionMessagesResponse,
  RenameSessionRequest,
  ApiErrorBody,
  StreamEvent,
} from './types.ts'

async function parseErrorDetail(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as ApiErrorBody
    if (body && typeof body.detail === 'string') {
      return body.detail
    }
  } catch {
    // fall through
  }
  return `Request failed with status ${response.status}`
}

async function requestJson<T>(input: RequestInfo, init?: RequestInit): Promise<T> {
  const response = await fetch(input, init)
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response))
  }
  return (await response.json()) as T
}

function jsonInit(body: unknown, signal?: AbortSignal): RequestInit {
  return {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  }
}

export async function uploadFile(file: File, signal?: AbortSignal): Promise<UploadResponse> {
  const formData = new FormData()
  formData.append('file', file)
  return requestJson<UploadResponse>('/upload', { method: 'POST', body: formData, signal })
}

export async function scrapeAndIndex(
  req: ScrapeAndIndexRequest,
  signal?: AbortSignal,
): Promise<ScrapeAndIndexResponse> {
  return requestJson<ScrapeAndIndexResponse>('/scrape_and_index', jsonInit(req, signal))
}

export async function deleteDocument(documentName: string): Promise<DeleteDocumentResponse> {
  return requestJson<DeleteDocumentResponse>(
    `/documents/${encodeURIComponent(documentName)}`,
    { method: 'DELETE' },
  )
}

const byName = (name: string) => new URLSearchParams({ name }).toString()

export const documentFileUrl = (name: string) => `/documents/file?${byName(name)}`

export async function getDocumentText(name: string, signal?: AbortSignal): Promise<DocumentText> {
  return requestJson<DocumentText>(`/documents/text?${byName(name)}`, { signal })
}

export async function saveNotes(name: string, text: string, keepalive = false): Promise<void> {
  await requestJson('/documents/notes', { ...jsonInit({ document: name, text }), method: 'PUT', keepalive })
}

export async function query(req: QueryRequest, signal?: AbortSignal): Promise<QueryResponse> {
  return requestJson<QueryResponse>('/query', jsonInit(req, signal))
}

export async function summarize(
  req: SummarizeRequest,
  signal?: AbortSignal,
): Promise<SummarizeResponse> {
  return requestJson<SummarizeResponse>('/summarize', jsonInit(req, signal))
}

export async function writeQuiz(req: QuizRequest): Promise<QuizQuestion[]> {
  return (await requestJson<{ questions: QuizQuestion[] }>('/quiz', jsonInit(req))).questions
}

export async function writeFlashcards(req: QuizRequest): Promise<Flashcard[]> {
  return (await requestJson<{ cards: Flashcard[] }>('/flashcards', jsonInit(req))).cards
}

export async function getDueCards(documents?: string[], signal?: AbortSignal): Promise<DueCards> {
  return requestJson<DueCards>('/flashcards/due', jsonInit({ documents }, signal))
}

export async function reviewCard(id: number, knew: boolean): Promise<void> {
  await requestJson(`/flashcards/${id}/review`, jsonInit({ knew }))
}

export async function deleteCard(id: number): Promise<void> {
  await requestJson(`/flashcards/${id}`, { method: 'DELETE' })
}

export async function resetDocuments(): Promise<ResetResponse> {
  return requestJson<ResetResponse>('/reset', { method: 'POST' })
}

export async function getStatus(signal?: AbortSignal): Promise<StatusResponse> {
  return requestJson<StatusResponse>('/status', { signal })
}

export async function listSessions(signal?: AbortSignal): Promise<SessionSummary[]> {
  return requestJson<SessionSummary[]>('/sessions', { signal })
}

export async function getSessionMessages(
  sessionId: string,
  signal?: AbortSignal,
): Promise<SessionMessagesResponse> {
  return requestJson<SessionMessagesResponse>(
    `/sessions/${encodeURIComponent(sessionId)}/messages`,
    { signal },
  )
}

export async function renameSession(
  sessionId: string,
  req: RenameSessionRequest,
): Promise<ResetResponse> {
  return requestJson<ResetResponse>(`/sessions/${encodeURIComponent(sessionId)}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  })
}

export async function deleteSession(sessionId: string): Promise<ResetResponse> {
  return requestJson<ResetResponse>(`/sessions/${encodeURIComponent(sessionId)}`, {
    method: 'DELETE',
  })
}

export function streamQuery(
  question: string,
  sessionId?: string,
  documents?: string[],
  signal?: AbortSignal,
): AsyncGenerator<StreamEvent> {
  const body: StreamQueryRequest = { question, session_id: sessionId, documents }
  return streamEvents('/stream_query', body, signal)
}

export function streamExplanation(req: ExplainRequest, signal?: AbortSignal): AsyncGenerator<StreamEvent> {
  return streamEvents('/documents/explain', req, signal)
}

/**
 * Posts a request and yields the parsed SSE frames of its reply.
 * Consumes the response body manually via a reader (not EventSource, since
 * this is a POST request).
 */
async function* streamEvents(
  path: string,
  body: unknown,
  signal?: AbortSignal,
): AsyncGenerator<StreamEvent> {
  const response = await fetch(path, jsonInit(body, signal))

  if (!response.ok || !response.body) {
    const detail = await parseErrorDetail(response)
    yield { type: 'error', error: detail }
    return
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) break

      buffer += decoder.decode(value, { stream: true })
      const lines = buffer.split('\n')
      buffer = lines.pop() ?? ''

      for (const line of lines) {
        if (!line.startsWith('data: ')) continue
        const data = line.slice(6)
        if (data === '[DONE]') continue

        let parsed: unknown
        try {
          parsed = JSON.parse(data)
        } catch {
          continue
        }

        if (parsed && typeof parsed === 'object') {
          const obj = parsed as Record<string, unknown>
          if (typeof obj.session_id === 'string') {
            yield { type: 'session', sessionId: obj.session_id }
          } else if (typeof obj.token === 'string') {
            yield { type: 'token', token: obj.token }
          } else if (typeof obj.final_answer === 'string') {
            yield {
              type: 'final',
              answer: obj.final_answer,
              sources: Array.isArray(obj.sources) ? (obj.sources as QueryResponse['sources']) : [],
            }
          } else if (typeof obj.error === 'string') {
            yield { type: 'error', error: obj.error }
          }
        }
      }
    }
  } finally {
    reader.releaseLock()
  }
}
