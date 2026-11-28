'use client'

import { Activity, ExternalLink } from 'lucide-react'

const GRAFANA_URL = process.env.NEXT_PUBLIC_GRAFANA_URL || ''
const PROMETHEUS_URL = process.env.NEXT_PUBLIC_PROMETHEUS_URL || ''

export default function ObservabilityPage() {
  return (
    <div>
      <h1 className="text-xl font-semibold mb-6">Observability</h1>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6 mb-8">
        <div className="bg-surface-2 border border-surface-4 rounded p-6">
          <div className="flex items-center gap-2 mb-3">
            <Activity size={18} className="text-accent" />
            <h2 className="text-sm font-medium">Grafana Dashboard</h2>
          </div>
          <p className="text-xs text-muted mb-4">
            View real-time metrics: request rate, latency percentiles (P50/P95/P99),
            error rate, per-stage latency breakdown, and Tempo traces.
          </p>
          {GRAFANA_URL ? (
            <a
              href={GRAFANA_URL}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1.5 px-4 py-2 bg-accent hover:bg-accent-hover text-white text-sm rounded transition-colors"
            >
              Open Grafana <ExternalLink size={12} />
            </a>
          ) : (
            <p className="text-xs font-mono text-muted">
              Set NEXT_PUBLIC_GRAFANA_URL in env for direct link (local Docker stack only).
            </p>
          )}
        </div>

        <div className="bg-surface-2 border border-surface-4 rounded p-6">
          <div className="flex items-center gap-2 mb-3">
            <Activity size={18} className="text-warning" />
            <h2 className="text-sm font-medium">Prometheus</h2>
          </div>
          <p className="text-xs text-muted mb-4">
            Query raw metrics and alert rules directly. All RAG pipeline metrics are exposed via /metrics.
          </p>
          {PROMETHEUS_URL ? (
            <a
              href={PROMETHEUS_URL}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1.5 px-4 py-2 bg-surface-4 hover:bg-surface-3 text-zinc-200 text-sm rounded transition-colors"
            >
              Open Prometheus <ExternalLink size={12} />
            </a>
          ) : (
            <p className="text-xs font-mono text-muted">
              Set NEXT_PUBLIC_PROMETHEUS_URL in env for direct link (local Docker stack only).
            </p>
          )}
        </div>
      </div>

      <div className="bg-surface-2 border border-surface-4 rounded p-6">
        <h2 className="text-sm font-medium mb-4 text-zinc-300">Available Metrics</h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {[
            { name: 'rag_http_requests_total', type: 'Counter', desc: 'HTTP requests by route, method, status class, and strategy' },
            { name: 'rag_http_request_errors_total', type: 'Counter', desc: 'Failed HTTP requests by route, method, status class, and strategy' },
            { name: 'rag_query_latency_seconds', type: 'Histogram', desc: 'End-to-end query latency' },
            { name: 'rag_retrieval_latency_seconds', type: 'Histogram', desc: 'Retrieval stage latency' },
            { name: 'rag_embedding_latency_seconds', type: 'Histogram', desc: 'Embedding generation latency' },
            { name: 'rag_reranking_latency_seconds', type: 'Histogram', desc: 'Cross-encoder reranking latency' },
            { name: 'rag_generation_latency_seconds', type: 'Histogram', desc: 'LLM generation latency' },
            { name: 'rag_llm_tokens_total', type: 'Counter', desc: 'LLM tokens consumed by token type' },
          ].map(m => (
            <div key={m.name} className="bg-surface-3 rounded p-3">
              <code className="text-xs font-mono text-accent">{m.name}</code>
              <span className="ml-2 text-[10px] bg-surface-4 px-1.5 py-0.5 rounded text-muted">{m.type}</span>
              <p className="text-xs text-muted mt-1">{m.desc}</p>
            </div>
          ))}
        </div>
      </div>

      <div className="bg-surface-2 border border-surface-4 rounded p-6 mt-6">
        <h2 className="text-sm font-medium mb-3 text-zinc-300">Distributed Tracing</h2>
        <p className="text-xs text-muted mb-2">
          Every RAG query emits an OpenTelemetry trace exported via OTel Collector to Tempo.
        </p>
        <p className="text-xs text-muted mb-3">
          Trace structure: <code className="text-accent">rag_pipeline -&gt; retrieve (embed_query, fuse, rerank) -&gt; build_prompt -&gt; llm_generate</code>
        </p>
        <p className="text-xs text-muted">
          Use the <code className="text-zinc-300">trace_id</code> displayed on Chat or Query Log responses to inspect spans in Grafana Tempo.
        </p>
      </div>
    </div>
  )
}
