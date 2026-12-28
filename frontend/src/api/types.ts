// Types mirroring the Inkling backend API contract.

export interface SourceInfo {
  file_name: string
  text: string
  score: number | null
  // Missing in chats saved before pages were recorded.
  page?: number | null
  scanned?: boolean
}

export interface UploadDetails {
  filename: string
  text_length: number
  /** Scanned pages the web version left out. */
  skipped_pages?: number
  indexed_documents: string[]
}

export interface UploadResponse {
  status: string
  message: string
  details: UploadDetails
}

export interface ScrapeAndIndexRequest {
  url: string
  session_id?: string
}

export interface ScrapeDetails {
  url: string
  title: string
  text_length: number
  indexed_documents: string[]
}

export interface ScrapeAndIndexResponse {
  status: string
  message: string
  details: ScrapeDetails
}

export interface DeleteDocumentResponse {
  status: string
  message: string
  deleted: string
  indexed_documents: string[]
}

export interface StreamQueryRequest {
  question: string
  session_id?: string
  // Left out to search every document.
  documents?: string[]
}

export interface QueryRequest {
  question: string
  session_id?: string
}

export interface QueryResponse {
  final_answer: string
  sources: SourceInfo[]
}

export interface DocumentPage {
  // Missing where a document has no pages, such as a web page.
  number: number | null
  text: string
  scanned: boolean
}

export interface DocumentText {
  pages: DocumentPage[]
  // Whether the original can be shown as well as its text.
  has_file: boolean
  // What the user has written about it.
  notes: string
}

export interface ExplainRequest {
  document: string
  page?: number
  text: string
}

export interface SummarizeRequest {
  max_length: number
  documents?: string[]
  style?: string
}

export interface SummarizeResponse {
  summary: string
  word_count: number
  source_documents: string[]
}

export interface QuizRequest {
  count: number
  topic?: string
  documents?: string[]
}

export interface QuizQuestion {
  question: string
  options: string[]
  // Position of the correct option, counted from 0.
  answer: number
  explanation: string
  source: SourceInfo
}

export interface Flashcard {
  id: number
  // Days until it comes back if you know it.
  gap_days: number
  front: string
  back: string
  source: SourceInfo
}

export interface DueCards {
  cards: Flashcard[]
  // The day more cards are due, as YYYY-MM-DD.
  next_due: string | null
}

export interface ResetResponse {
  status: string
  message: string
}

export interface VisitorLimits {
  documents: number
  unused_days: number
}

export interface StatusDetails {
  model: string
  has_documents: boolean
  indexed_documents: string[]
  document_count: number
  /** The simple version, which can’t read scans and forgets documents when it sleeps. */
  web_version: boolean
  max_file_mb: number
  /** Set only on a server where each visitor has their own space. */
  visitor_limits: VisitorLimits | null
}

export interface StatusResponse {
  status: string
  message: string
  details: StatusDetails
}

export interface SessionSummary {
  session_id: string
  title: string | null
  created_at: string
  updated_at: string
  message_count: number
}

export interface SessionMessage {
  role: 'user' | 'assistant'
  content: string
  sources: SourceInfo[] | null
  created_at: string
}

export interface SessionMessagesResponse {
  session_id: string
  messages: SessionMessage[]
}

export interface RenameSessionRequest {
  title: string
}

export interface ApiErrorBody {
  detail: string
}

// Discriminated union of parsed SSE frames from /stream_query and /documents/explain.
export type StreamEvent =
  | { type: 'session'; sessionId: string }
  | { type: 'token'; token: string }
  | { type: 'final'; answer: string; sources: SourceInfo[] }
  | { type: 'error'; error: string }
