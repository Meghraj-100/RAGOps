import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import ChatPage from '@/app/chat/page'
import { api } from '@/lib/api'

vi.mock('@/lib/api', () => ({
  api: {
    query: vi.fn(),
    queryStream: vi.fn(),
  },
}))

describe('ChatPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('renders empty prompt state and disables submit when empty', () => {
    render(<ChatPage />)
    expect(screen.getByText(/Enter a question above/i)).toBeInTheDocument()
    const submitBtn = screen.getByRole('button', { name: /Ask/i })
    expect(submitBtn).toBeDisabled()
  })

  it('submits non-streaming query and displays answer and sources', async () => {
    vi.mocked(api.query).mockResolvedValueOnce({
      query_log_id: 'ql-123',
      question: 'How does HNSW work?',
      strategy: 'hybrid-search',
      num_chunks_retrieved: 1,
      answer: 'HNSW is a hierarchical navigable small world graph index.',
      sources: [
        {
          chunk_id: 'c-1',
          document_id: 'd-1',
          document_filename: 'pgvector.txt',
          chunk_index: 2,
          content: 'HNSW builds multilayer graphs.',
          score: 0.9123,
        },
      ],
      latency_ms: 42.5,
      embedding_latency_ms: 4.1,
      retrieval_latency_ms: 8.2,
      generation_latency_ms: 30.2,
      ttft_ms: null,
      trace_id: 'trace-abc',
    })

    render(<ChatPage />)
    fireEvent.click(screen.getByLabelText(/Stream tokens/i))
    fireEvent.change(screen.getByLabelText(/Retrieval Strategy/i), {
      target: { value: 'hybrid-search' },
    })
    fireEvent.change(screen.getByLabelText(/Ask a question/i), {
      target: { value: 'How does HNSW work?' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Ask/i }))

    await waitFor(() => {
      expect(screen.getByText(/HNSW is a hierarchical navigable small world graph index\./)).toBeInTheDocument()
    })
    expect(screen.getByText('pgvector.txt')).toBeInTheDocument()
    expect(screen.getByText(/Trace: trace-abc/)).toBeInTheDocument()
  })

  it('handles streaming SSE callbacks and displays TTFT', async () => {
    vi.mocked(api.queryStream).mockImplementationOnce(async (_q, _s, _k, callbacks) => {
      callbacks.onMetadata?.({
        query_log_id: 'ql-stream',
        strategy: 'vector-similarity',
        num_chunks_retrieved: 1,
        sources: [],
        embedding_latency_ms: 3.0,
        retrieval_latency_ms: 5.0,
        trace_id: 'trace-stream',
      })
      callbacks.onToken?.('FastAPI ')
      callbacks.onToken?.('uses ASGI.')
      callbacks.onDone?.({
        query_log_id: 'ql-stream',
        strategy: 'vector-similarity',
        num_chunks_retrieved: 1,
        latency_ms: 120.0,
        embedding_latency_ms: 3.0,
        retrieval_latency_ms: 5.0,
        generation_latency_ms: 112.0,
        ttft_ms: 45.0,
        trace_id: 'trace-stream',
      })
    })

    render(<ChatPage />)
    fireEvent.change(screen.getByLabelText(/Ask a question/i), {
      target: { value: 'What is FastAPI?' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Ask/i }))

    await waitFor(() => {
      expect(screen.getByText('FastAPI uses ASGI.')).toBeInTheDocument()
    })
    expect(screen.getByText('45 ms')).toBeInTheDocument()
  })

  it('renders error alert when query fails', async () => {
    vi.mocked(api.queryStream).mockRejectedValueOnce(new Error('Upstream service timed out'))

    render(<ChatPage />)
    fireEvent.change(screen.getByLabelText(/Ask a question/i), {
      target: { value: 'Will this fail?' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Ask/i }))

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('Upstream service timed out')
    })
  })
})
