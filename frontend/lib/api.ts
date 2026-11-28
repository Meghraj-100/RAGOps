/**
 * API client for the RAGOps backend.
 * Browser requests go through Next.js server-side /api/v1 proxy routes so BACKEND_API_KEY stays server-only.
 */

function getApiBase(): string {
  if (typeof window !== 'undefined') {
    return ''
  }
  const base = process.env.API_URL_SERVER || process.env.NEXT_PUBLIC_API_URL || ''
  return base.replace(/\/+$/, '')
}

function getServerHeaders(): Record<string, string> {
  if (typeof window !== 'undefined') return {}
  const key = process.env.BACKEND_API_KEY || ''
  return key ? { 'X-API-Key': key } : {}
}

export class ApiClientError extends Error {
  status: number
  code?: string
  requestId?: string
  traceId?: string

  constructor(message: string, status: number, code?: string, requestId?: string, traceId?: string) {
    super(message)
    this.name = 'ApiClientError'
    this.status = status
    this.code = code
    this.requestId = requestId
    this.traceId = traceId
  }
}

async function parseErrorResponse(res: Response): Promise<ApiClientError> {
  const fallback = `Request failed with status ${res.status}`
  try {
    const text = await res.text()
    const parsed = JSON.parse(text)
    if (parsed?.error?.message) {
      return new ApiClientError(
        parsed.error.message,
        res.status,
        parsed.error.code,
        parsed.error.request_id,
        parsed.error.trace_id,
      )
    }
    if (parsed?.detail) {
      return new ApiClientError(String(parsed.detail), res.status)
    }
    return new ApiClientError(text || fallback, res.status)
  } catch {
    return new ApiClientError(fallback, res.status)
  }
}

async function apiFetch<T>(path: string, options?: RequestInit & { timeoutMs?: number }): Promise<T> {
  const timeoutMs = options?.timeoutMs ?? 45000
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), timeoutMs)

  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...getServerHeaders(),
    ...(options?.headers as Record<string, string> | undefined),
  }

  try {
    const res = await fetch(`${getApiBase()}${path}`, {
      ...options,
      headers,
      signal: controller.signal,
    })
    if (!res.ok) {
      throw await parseErrorResponse(res)
    }
    return res.json()
  } catch (err: unknown) {
    if (err instanceof ApiClientError) throw err
    if (err instanceof Error && err.name === 'AbortError') {
      throw new ApiClientError('Request timed out. Please try again.', 504, 'client_timeout')
    }
    throw new ApiClientError('Unable to connect to the API server.', 503, 'network_error')
  } finally {
    clearTimeout(timer)
  }
}

// ── Types ────────────────────────────────────────────────────────

export interface DashboardStats {
  total_documents: number
  total_chunks: number
  total_queries: number
  total_eval_runs: number
  avg_latency_ms: number
  p95_latency_ms: number
  error_rate: number
  latest_eval: EvalRun | null
  recent_queries: QueryLog[]
  recent_evals: EvalRun[]
}

export interface Document {
  id: string
  filename: string
  file_type: string
  file_size: number
  status: string
  chunk_count: number
  error_message: string | null
  created_at: string
}

export interface QueryLog {
  id: string
  question: string
  answer: string | null
  retrieval_strategy: string
  num_chunks_retrieved: number
  latency_ms: number
  error: string | null
  trace_id: string | null
  created_at: string
}

export interface QueryLogDetail extends QueryLog {
  retrieved_chunk_ids: string[]
  embedding_latency_ms: number
  retrieval_latency_ms: number
  generation_latency_ms: number
  token_usage: Record<string, number> | null
}

export interface Source {
  chunk_id: string
  document_id: string
  document_filename: string
  content: string
  chunk_index: number
  score: number
}

export interface QueryResponse {
  query_log_id: string
  question: string
  answer: string
  sources: Source[]
  strategy: string
  num_chunks_retrieved: number
  latency_ms: number
  embedding_latency_ms: number
  retrieval_latency_ms: number
  generation_latency_ms: number
  ttft_ms?: number | null
  cache_hit?: boolean
  trace_id: string | null
}

export interface EvalRun {
  id: string
  strategy: string
  dataset_name: string
  llm_model: string | null
  embedding_model: string | null
  reranker_model: string | null
  top_k: number
  total_cases: number
  hit_at_1: number
  hit_at_3: number
  hit_at_5: number
  mrr: number
  avg_latency_ms: number
  p50_latency_ms: number
  p95_latency_ms: number
  regression_detected: boolean
  created_at: string
}

export interface EvalRunDetail extends EvalRun {
  case_results: CaseResult[]
}

export interface CaseResult {
  case_id: string
  question: string
  hit_at_1: number
  hit_at_3: number
  hit_at_5: number
  mrr: number
  latency_ms: number
  retrieved_count: number
  error: string | null
}

export interface EvalCompare {
  run_a: EvalRun
  run_b: EvalRun
  deltas: Record<string, number>
}

export interface HealthStatus {
  status: string
  database: string
  llm: string
  llm_model: string
  embedding_model: string
  reranker_model: string
  reranker_enabled: boolean
}

export interface StreamCallbacks {
  onMetadata?: (meta: {
    query_log_id: string
    strategy: string
    num_chunks_retrieved: number
    sources: Source[]
    embedding_latency_ms: number
    retrieval_latency_ms: number
    trace_id: string | null
  }) => void
  onToken?: (text: string) => void
  onDone?: (summary: {
    query_log_id: string
    strategy: string
    num_chunks_retrieved: number
    latency_ms: number
    embedding_latency_ms: number
    retrieval_latency_ms: number
    generation_latency_ms: number
    ttft_ms: number | null
    trace_id: string | null
  }) => void
}

// ── API Methods ──────────────────────────────────────────────────

export const api = {
  health: () => apiFetch<HealthStatus>('/api/v1/health'),

  dashboard: () => apiFetch<DashboardStats>('/api/v1/dashboard'),

  listDocuments: () => apiFetch<{ documents: Document[]; total: number }>('/api/v1/documents'),

  getDocument: (id: string) => apiFetch<Document>(`/api/v1/documents/${id}`),

  uploadDocument: async (file: File): Promise<Document> => {
    const formData = new FormData()
    formData.append('file', file)
    const res = await fetch(`${getApiBase()}/api/v1/documents/ingest`, {
      method: 'POST',
      body: formData,
      headers: getServerHeaders(),
    })
    if (!res.ok) throw await parseErrorResponse(res)
    return res.json()
  },

  deleteDocument: async (id: string): Promise<void> => {
    const res = await fetch(`${getApiBase()}/api/v1/documents/${id}`, {
      method: 'DELETE',
      headers: getServerHeaders(),
    })
    if (!res.ok) throw await parseErrorResponse(res)
  },

  query: (question: string, strategy: string, topK: number) =>
    apiFetch<QueryResponse>('/api/v1/query', {
      method: 'POST',
      body: JSON.stringify({ question, strategy, top_k: topK }),
    }),

  queryStream: async (
    question: string,
    strategy: string,
    topK: number,
    callbacks: StreamCallbacks,
  ): Promise<void> => {
    const controller = new AbortController()
    const timer = setTimeout(() => controller.abort(), 60000)

    try {
      const res = await fetch(`${getApiBase()}/api/v1/query/stream`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...getServerHeaders(),
        },
        body: JSON.stringify({ question, strategy, top_k: topK }),
        signal: controller.signal,
      })

      if (!res.ok) {
        throw await parseErrorResponse(res)
      }
      if (!res.body) {
        throw new ApiClientError('Streaming body unavailable.', 502)
      }

      const reader = res.body.getReader()
      const decoder = new TextDecoder()
      let buffer = ''

      while (true) {
        const { done, value } = await reader.read()
        if (done) break
        buffer += decoder.decode(value, { stream: true })

        const frames = buffer.split('\n\n')
        buffer = frames.pop() ?? ''

        for (const frame of frames) {
          if (!frame.trim()) continue
          let eventType = 'message'
          let dataLine = ''
          for (const line of frame.split('\n')) {
            if (line.startsWith('event:')) {
              eventType = line.slice(6).trim()
            } else if (line.startsWith('data:')) {
              dataLine += line.slice(5).trim()
            }
          }
          if (!dataLine) continue
          const payload = JSON.parse(dataLine)
          if (eventType === 'metadata') {
            callbacks.onMetadata?.(payload)
          } else if (eventType === 'token') {
            callbacks.onToken?.(payload.text || '')
          } else if (eventType === 'done') {
            callbacks.onDone?.(payload)
          } else if (eventType === 'error') {
            throw new ApiClientError(
              payload?.error?.message || 'Streaming query failed.',
              payload?.error?.status_code || 500,
              payload?.error?.code,
              undefined,
              payload?.error?.trace_id,
            )
          }
        }
      }
    } catch (err: unknown) {
      if (err instanceof ApiClientError) throw err
      if (err instanceof Error && err.name === 'AbortError') {
        throw new ApiClientError('Streaming request timed out.', 504, 'client_timeout')
      }
      throw new ApiClientError('Unable to stream response from backend.', 503, 'network_error')
    } finally {
      clearTimeout(timer)
    }
  },

  listQueries: (limit = 50, offset = 0) =>
    apiFetch<QueryLog[]>(`/api/v1/queries?limit=${limit}&offset=${offset}`),

  getQuery: (id: string) => apiFetch<QueryLogDetail>(`/api/v1/queries/${id}`),

  listEvaluations: () => apiFetch<EvalRun[]>('/api/v1/evaluations'),

  getEvaluation: (id: string) => apiFetch<EvalRunDetail>(`/api/v1/evaluations/${id}`),

  runEvaluation: (strategy: string, datasetName: string, topK: number) =>
    apiFetch<EvalRun>('/api/v1/evaluations/run', {
      method: 'POST',
      body: JSON.stringify({ strategy, dataset_name: datasetName, top_k: topK }),
    }),

  compareEvaluations: (runAId: string, runBId: string) =>
    apiFetch<EvalCompare>(`/api/v1/evaluations/compare/${runAId}/${runBId}`),
}
