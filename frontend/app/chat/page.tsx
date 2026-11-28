'use client'

import { useState } from 'react'
import { api, Source } from '@/lib/api'
import { Send, Clock, Layers, Zap, FileText, Radio } from 'lucide-react'

const STRATEGIES = [
  { value: 'vector-similarity', label: 'Vector Similarity' },
  { value: 'hybrid-search', label: 'Hybrid Search' },
  { value: 'reranking', label: 'Reranking' },
  { value: 'multi-query', label: 'Multi-Query' },
]

interface ChatResultState {
  query_log_id: string
  strategy: string
  num_chunks_retrieved: number
  sources: Source[]
  answer: string
  latency_ms: number | null
  embedding_latency_ms: number
  retrieval_latency_ms: number
  generation_latency_ms: number | null
  ttft_ms: number | null
  trace_id: string | null
  streaming: boolean
}

export default function ChatPage() {
  const [question, setQuestion] = useState('')
  const [strategy, setStrategy] = useState('vector-similarity')
  const [topK, setTopK] = useState(5)
  const [useStream, setUseStream] = useState(true)
  const [loading, setLoading] = useState(false)
  const [result, setResult] = useState<ChatResultState | null>(null)
  const [error, setError] = useState<string | null>(null)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    const trimmed = question.trim()
    if (!trimmed) return
    setLoading(true)
    setError(null)
    setResult(null)

    try {
      if (useStream) {
        await api.queryStream(trimmed, strategy, topK, {
          onMetadata: (meta) => {
            setResult({
              query_log_id: meta.query_log_id,
              strategy: meta.strategy,
              num_chunks_retrieved: meta.num_chunks_retrieved,
              sources: meta.sources,
              answer: '',
              latency_ms: null,
              embedding_latency_ms: meta.embedding_latency_ms,
              retrieval_latency_ms: meta.retrieval_latency_ms,
              generation_latency_ms: null,
              ttft_ms: null,
              trace_id: meta.trace_id,
              streaming: true,
            })
          },
          onToken: (text) => {
            setResult(prev =>
              prev ? { ...prev, answer: prev.answer + text } : prev,
            )
          },
          onDone: (summary) => {
            setResult(prev =>
              prev
                ? {
                    ...prev,
                    latency_ms: summary.latency_ms,
                    embedding_latency_ms: summary.embedding_latency_ms,
                    retrieval_latency_ms: summary.retrieval_latency_ms,
                    generation_latency_ms: summary.generation_latency_ms,
                    ttft_ms: summary.ttft_ms,
                    trace_id: summary.trace_id,
                    streaming: false,
                  }
                : prev,
            )
          },
        })
      } else {
        const res = await api.query(trimmed, strategy, topK)
        setResult({
          query_log_id: res.query_log_id,
          strategy: res.strategy,
          num_chunks_retrieved: res.num_chunks_retrieved,
          sources: res.sources,
          answer: res.answer,
          latency_ms: res.latency_ms,
          embedding_latency_ms: res.embedding_latency_ms,
          retrieval_latency_ms: res.retrieval_latency_ms,
          generation_latency_ms: res.generation_latency_ms,
          ttft_ms: res.ttft_ms ?? null,
          trace_id: res.trace_id,
          streaming: false,
        })
      }
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Query failed.'
      setError(msg)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="max-w-4xl">
      <h1 className="text-xl font-semibold mb-6">Chat</h1>

      <form onSubmit={handleSubmit} className="mb-6">
        <div className="flex flex-wrap gap-3 mb-3 items-center">
          <div>
            <label htmlFor="strategy-select" className="sr-only">Retrieval Strategy</label>
            <select
              id="strategy-select"
              value={strategy}
              onChange={e => setStrategy(e.target.value)}
              className="bg-surface-2 border border-surface-4 rounded px-3 py-2 text-sm text-zinc-200 focus:outline-none focus:border-accent"
            >
              {STRATEGIES.map(s => (
                <option key={s.value} value={s.value}>{s.label}</option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="topk-select" className="sr-only">Top K Chunks</label>
            <select
              id="topk-select"
              value={topK}
              onChange={e => setTopK(Number(e.target.value))}
              className="bg-surface-2 border border-surface-4 rounded px-3 py-2 text-sm text-zinc-200 focus:outline-none focus:border-accent"
            >
              {[3, 5, 8, 10].map(k => (
                <option key={k} value={k}>Top {k}</option>
              ))}
            </select>
          </div>

          <label className="flex items-center gap-2 text-xs text-zinc-300 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={useStream}
              onChange={e => setUseStream(e.target.checked)}
              className="accent-accent"
            />
            Stream tokens
          </label>
        </div>

        <div className="flex flex-col sm:flex-row gap-2">
          <label htmlFor="question-input" className="sr-only">Ask a question</label>
          <input
            id="question-input"
            type="text"
            value={question}
            onChange={e => setQuestion(e.target.value)}
            placeholder="Ask a question about your documents..."
            maxLength={2000}
            className="flex-1 bg-surface-2 border border-surface-4 rounded px-4 py-3 text-sm text-zinc-200 placeholder:text-muted focus:outline-none focus:border-accent"
            disabled={loading}
          />
          <button
            type="submit"
            disabled={loading || !question.trim()}
            className="px-4 py-3 bg-accent hover:bg-accent-hover disabled:opacity-50 text-white rounded transition-colors flex items-center justify-center gap-2 text-sm"
          >
            <Send size={14} />
            {loading ? 'Querying...' : 'Ask'}
          </button>
        </div>
      </form>

      {error && (
        <div role="alert" className="bg-danger/10 border border-danger/20 text-danger text-sm p-3 rounded mb-4">
          {error}
        </div>
      )}

      {!loading && !error && !result && (
        <div className="bg-surface-2 border border-surface-4 rounded p-6 text-sm text-muted">
          Enter a question above to retrieve relevant passages and generate a grounded answer.
        </div>
      )}

      {result && (
        <div className="space-y-4">
          <div className="flex flex-wrap gap-3 text-xs">
            <div className="flex items-center gap-1.5 px-3 py-1.5 bg-surface-2 border border-surface-4 rounded">
              <Zap size={12} className="text-accent" />
              <span className="text-muted">Strategy:</span>
              <span className="font-mono text-zinc-200">{result.strategy}</span>
            </div>
            <div className="flex items-center gap-1.5 px-3 py-1.5 bg-surface-2 border border-surface-4 rounded">
              <Layers size={12} className="text-accent" />
              <span className="text-muted">Retrieved:</span>
              <span className="font-mono text-zinc-200">{result.num_chunks_retrieved} chunks</span>
            </div>
            <div className="flex items-center gap-1.5 px-3 py-1.5 bg-surface-2 border border-surface-4 rounded">
              <Clock size={12} className="text-accent" />
              <span className="text-muted">Latency:</span>
              <span className="font-mono text-zinc-200">
                {result.latency_ms !== null ? `${result.latency_ms.toFixed(0)} ms` : 'Streaming...'}
              </span>
            </div>
            {result.ttft_ms !== null && (
              <div className="flex items-center gap-1.5 px-3 py-1.5 bg-surface-2 border border-surface-4 rounded">
                <Radio size={12} className="text-success" />
                <span className="text-muted">TTFT:</span>
                <span className="font-mono text-zinc-200">{result.ttft_ms.toFixed(0)} ms</span>
              </div>
            )}
          </div>

          <div className="bg-surface-2 border border-surface-4 rounded p-3">
            <p className="text-xs text-muted mb-2">Latency Breakdown (Backend Measured)</p>
            <div className="flex flex-wrap gap-6 text-xs font-mono">
              <span>Embedding: <span className="text-zinc-200">{result.embedding_latency_ms.toFixed(1)}ms</span></span>
              <span>Retrieval: <span className="text-zinc-200">{result.retrieval_latency_ms.toFixed(1)}ms</span></span>
              <span>
                Generation:{' '}
                <span className="text-zinc-200">
                  {result.generation_latency_ms !== null ? `${result.generation_latency_ms.toFixed(1)}ms` : 'streaming...'}
                </span>
              </span>
            </div>
          </div>

          <div className="bg-surface-2 border border-surface-4 rounded p-4">
            <h3 className="text-sm font-medium mb-3 text-zinc-300">Answer</h3>
            <div className="text-sm text-zinc-200 whitespace-pre-wrap leading-relaxed">
              {result.answer || (result.streaming ? 'Generating answer...' : '')}
            </div>
          </div>

          {result.sources.length > 0 && (
            <div className="bg-surface-2 border border-surface-4 rounded p-4">
              <h3 className="text-sm font-medium mb-3 text-zinc-300">Sources ({result.sources.length})</h3>
              <div className="space-y-3">
                {result.sources.map((source) => (
                  <div key={source.chunk_id} className="border border-surface-3 rounded p-3">
                    <div className="flex items-center justify-between mb-2">
                      <div className="flex items-center gap-2 text-xs">
                        <FileText size={12} className="text-accent" />
                        <span className="font-mono text-zinc-300">{source.document_filename}</span>
                        <span className="text-muted">Chunk {source.chunk_index}</span>
                      </div>
                      <span className="text-xs font-mono text-muted">
                        Score: {source.score.toFixed(4)}
                      </span>
                    </div>
                    <p className="text-xs text-zinc-400 line-clamp-3">{source.content}</p>
                  </div>
                ))}
              </div>
            </div>
          )}

          {result.trace_id && (
            <p className="text-xs text-muted font-mono">
              Trace: {result.trace_id} · Query Log: {result.query_log_id}
            </p>
          )}
        </div>
      )}
    </div>
  )
}
