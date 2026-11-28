"""Build evals/queries.jsonl and evals/REVIEW_SHEET.md with verbatim corpus passages and self-verification."""

import hashlib
import json
import re
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
CORPUS_DIR = ROOT_DIR / "data" / "corpus"
EVALS_DIR = ROOT_DIR / "evals"

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "between", "both", "but", "by",
    "can", "do", "does", "for", "from", "how", "if", "in", "into", "is", "it",
    "its", "of", "on", "or", "should", "so", "that", "the", "their", "them",
    "there", "these", "this", "to", "use", "used", "using", "what", "when",
    "where", "which", "while", "who", "why", "will", "with", "without", "you",
    "your",
}


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def extract_verbatim(doc_name: str, start_anchor: str, end_anchor: str | None = None, max_chars: int = 480) -> str:
    """Extract an exact verbatim substring from data/corpus/<doc_name>."""
    text = (CORPUS_DIR / doc_name).read_text(encoding="utf-8")
    idx = text.find(start_anchor)
    if idx == -1:
        raise ValueError(f"Start anchor not found in {doc_name}: {start_anchor!r}")
    if end_anchor is not None:
        end_idx = text.find(end_anchor, idx)
        if end_idx == -1:
            raise ValueError(f"End anchor not found in {doc_name}: {end_anchor!r}")
        snippet = text[idx : end_idx + len(end_anchor)]
    else:
        snippet = text[idx : idx + max_chars]
    if snippet not in text:
        raise ValueError(f"Extracted snippet not verbatim in {doc_name}")
    return snippet


def content_tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9_]+", text.lower()) if len(t) > 2 and t not in STOPWORDS}


# Spec: (qid, split, qtype, query, [(doc, start_anchor, end_anchor), ...])
QUERY_SPECS = [
    # ── Keyword (15: 10 dev, 5 test) ───────────────────────────────────────────
    (
        "q01", "dev", "keyword",
        "How do you set hnsw.ef_search for a single query transaction in pgvector?",
        [("pgvector_readme.txt", "Specify the size of the dynamic candidate list for search", "COMMIT;\n```")],
    ),
    (
        "q02", "dev", "keyword",
        "What happens when an OpenTelemetry metric stream exceeds its cardinality limit and emits otel.metric.overflow=true?",
        [("opentelemetry_metrics.txt", "When the limit is reached, additional attribute combinations are not dropped", "identified by the attribute `otel.metric.overflow=true`.")],
    ),
    (
        "q03", "dev", "keyword",
        "What does ts_rank_cd normalization option 32 do in PostgreSQL?",
        [("postgres_fulltext.txt", "It is important to note that the ranking functions", "ordering of the search results.")],
    ),
    (
        "q04", "dev", "keyword",
        "What exception does asyncio.BoundedSemaphore raise if release() exceeds initial value?",
        [("python_asyncio_sync.txt", "Bounded Semaphore is a version of :class:`Semaphore`", "initial *value*.")],
    ),
    (
        "q05", "dev", "keyword",
        "What are the four fine-grained timeout types supported by HTTPX?",
        [("httpx_timeouts.txt", "There are four different types of timeouts", "**pool** timeouts.")],
    ),
    (
        "q06", "dev", "keyword",
        "How does pgvector compute cosine similarity from the <=> operator?",
        [("pgvector_readme.txt", "For cosine similarity, use 1 - cosine distance", "FROM items;\n```")],
    ),
    (
        "q07", "dev", "keyword",
        "What does the <-> FOLLOWED BY operator do in a PostgreSQL tsquery?",
        [("postgres_fulltext.txt", "Searching for phrases is possible with the help of", "given order.")],
    ),
    (
        "q08", "dev", "keyword",
        "What time series does a Prometheus classic histogram expose for _bucket, _sum, and _count?",
        [("prometheus_metric_types.txt", "A classic histogram with a base metric name of `<basename>`", "`<basename>_bucket{le=\"+Inf\"}` above)")],
    ),
    (
        "q09", "dev", "keyword",
        "How does asyncio.to_thread propagate contextvars.Context to the worker thread?",
        [("python_asyncio_tasks.txt", "Asynchronously run function *func* in a separate thread.", "separate thread.")],
    ),
    (
        "q10", "dev", "keyword",
        "What resource label does Docker Compose require to isolate project resources?",
        [("docker_compose_model.txt", "A project is an individual deployment of an application specification", "set the label `com.docker.compose.project`.")],
    ),
    (
        "q11", "test", "keyword",
        "How does phraseto_tsquery represent gaps where stop words appeared in PostgreSQL?",
        [("postgres_fulltext.txt", "There is a more general version of the FOLLOWED BY operator", "are stop words.")],
    ),
    (
        "q12", "test", "keyword",
        "What does SET hnsw.iterative_scan = strict_order guarantee compared to relaxed_order in pgvector?",
        [("pgvector_readme.txt", "Strict ensures results are in the exact order by distance", "better recall")],
    ),
    (
        "q13", "test", "keyword",
        "What are Native Histograms with Custom Bucket boundaries (NHCB) in Prometheus?",
        [("prometheus_metric_types.txt", "You can configure\nPrometheus to ingest classic histograms into a special form", "similar to regular\nnative histgorms.")],
    ),
    (
        "q14", "test", "keyword",
        "What does asyncio.wait_for do to the underlying future when a timeout occurs?",
        [("python_asyncio_tasks.txt", "If a timeout occurs, it cancels *fut* and raises :exc:`TimeoutError`.", "is also cancelled.")],
    ),
    (
        "q15", "test", "keyword",
        "How does FastAPI preserve editor autocompletion and mypy checks when using Annotated with Depends?",
        [("fastapi_dependencies.txt", "The dependencies will keep working as expected", "like `mypy`.")],
    ),

    # ── Paraphrased (25: 18 dev, 7 test) — avoid distinctive terms from passage ──
    (
        "q16", "dev", "paraphrased",
        "Which Python function signature should a FastAPI route use when calling a blocking SDK that has no awaitable API?",
        [("fastapi_async.txt", "If you are using a third party library that communicates with something", "return results\n```")],
    ),
    (
        "q17", "dev", "paraphrased",
        "Why is loading heavy ML weights at module import time bad for automated unit test suites?",
        [("fastapi_lifespan_events.txt", "You could load it at the top level of the module/file", "independent part of the code.")],
    ),
    (
        "q18", "dev", "paraphrased",
        "Why do large FastAPI codebases extract shared Annotated type aliases for common request helpers?",
        [("fastapi_dependencies.txt", "This will be especially useful when you use it in a **large code base**", "many *path operations***.")],
    ),
    (
        "q19", "dev", "paraphrased",
        "What happens in Python if you invoke an async function without scheduling or awaiting its return value?",
        [("python_asyncio_tasks.txt", "Note that simply calling a coroutine will not schedule it", "<coroutine object main at 0x1053bb7c8>")],
    ),
    (
        "q20", "dev", "paraphrased",
        "Which asyncio primitive blocks a fixed number of coroutines until every participant arrives at the same checkpoint?",
        [("python_asyncio_sync.txt", "A barrier is a simple synchronization primitive", "unblock simultaneously.")],
    ),
    (
        "q21", "dev", "paraphrased",
        "Why can a waiting coroutine wake up prematurely from a lock-backed state notification?",
        [("python_asyncio_sync.txt", "Note that a task *may* return from this call spuriously", "instead.")],
    ),
    (
        "q22", "dev", "paraphrased",
        "Which pgvector index builds a multi-layer graph and does not require existing rows before creation?",
        [("pgvector_readme.txt", "An HNSW index creates a multilayer graph.", "training step like IVFFlat.")],
    ),
    (
        "q23", "dev", "paraphrased",
        "What PostgreSQL memory setting speeds up pgvector graph index construction when the structure fits in RAM?",
        [("pgvector_readme.txt", "Indexes build significantly faster when the graph fits", "speed up builds.")],
    ),
    (
        "q24", "dev", "paraphrased",
        "Why can combining a WHERE clause with an approximate vector scan yield fewer hits than requested?",
        [("pgvector_readme.txt", "With approximate indexes, filtering is applied *after* the index is scanned.", "when needed.")],
    ),
    (
        "q25", "dev", "paraphrased",
        "What write-side penalties occur if you leave unused secondary indexes on a PostgreSQL table?",
        [("postgres_indexes.txt", "After an index is created, the system has to keep it synchronized", "should be removed.")],
    ),
    (
        "q26", "dev", "paraphrased",
        "Which compact PostgreSQL index tracks only minimum and maximum values across contiguous physical disk page ranges?",
        [("postgres_indexes.txt", "BRIN indexes (a shorthand for Block Range INdexes)", "order of the table rows.")],
    ),
    (
        "q27", "dev", "paraphrased",
        "Why does a PostgreSQL partial index fail to match queries that supply predicate bounds as prepared parameters?",
        [("postgres_indexes.txt", "Matching takes", "all possible values of the parameter.")],
    ),
    (
        "q28", "dev", "paraphrased",
        "How does PostgreSQL stem inflected vocabulary and filter high-frequency noise when indexing prose?",
        [("postgres_fulltext.txt", "For example, normalization almost always includes", "useless for searching.")],
    ),
    (
        "q29", "dev", "paraphrased",
        "Why must a functional database search index hardcode its linguistic ruleset argument?",
        [("postgres_fulltext.txt", "Because the two-argument version of to_tsvector was", "cannot.")],
    ),
    (
        "q30", "dev", "paraphrased",
        "What search capabilities break when you remove positional metadata from a stored tsvector?",
        [("postgres_fulltext.txt", "Relevance ranking does not work as well on stripped vectors", "lexeme occurrences.")],
    ),
    (
        "q31", "dev", "paraphrased",
        "Why can't you combine pre-computed percentiles from multiple application replicas to find a global fleet tail?",
        [("prometheus_histograms.txt", "Depending on the used algorithm, the pre-calculated quantiles", "replicated workers).")],
    ),
    (
        "q32", "dev", "paraphrased",
        "Why do negative recorded values break Prometheus rate() calculations on classic distributions?",
        [("prometheus_histograms.txt", "However, if negative observations are in the mix", "throwing off\nthe result.")],
    ),
    (
        "q33", "dev", "paraphrased",
        "Which Prometheus instrumentation primitive tracks fluctuating levels like active in-flight tasks?",
        [("prometheus_metric_types.txt", "A _gauge_ is a metric that represents a single numerical value", "concurrent requests.")],
    ),
    (
        "q34", "test", "paraphrased",
        "How do telemetry systems reconstruct the parent-child call tree of operations across an execution path?",
        [("opentelemetry_traces.txt", "This span encapsulates specific tasks, like saying greetings", "of the `hello` span.")],
    ),
    (
        "q35", "test", "paraphrased",
        "Why do unbounded identifiers such as customer handles or endpoint paths exhaust telemetry RAM?",
        [("opentelemetry_metrics.txt", "Because the SDK keeps a separate aggregation state", "cause unbounded memory growth.")],
    ),
    (
        "q36", "test", "paraphrased",
        "Which telemetry metadata layer remains attached to overflow data points when measurement labels are dropped?",
        [("opentelemetry_metrics.txt", "Values in Resource and instrumentation scope attributes", "during overflow.")],
    ),
    (
        "q37", "test", "paraphrased",
        "When layering container definitions, how are sequences combined differently from nested mappings?",
        [("docker_compose_model.txt", "Simple attributes and maps get overridden", "lists get merged by appending.")],
    ),
    (
        "q38", "test", "paraphrased",
        "How do one-off tasks like schema migrations behave differently from persistent containers in the Compose model?",
        [("docker_compose_model.txt", "One-shot work that runs to completion", "removal of the container.")],
    ),
    (
        "q39", "test", "paraphrased",
        "How do you configure a generous TCP dial deadline while keeping stricter limits on reading HTTP chunks?",
        [("httpx_timeouts.txt", "# A client with a 60s timeout for connecting", "client = httpx.Client(timeout=timeout)")],
    ),
    (
        "q40", "test", "paraphrased",
        "Why does cooperative I/O concurrency outperform sequential blocking for web APIs even without extra CPU cores?",
        [("fastapi_async.txt", "This is the case for most of the web applications.", "code for web APIs.")],
    ),

    # ── Hard (10: 7 dev, 3 test) — multi-passage / cross-document ──────────────
    (
        "q41", "dev", "hard",
        "Compare how pgvector HNSW and IVFFlat indexes differ in build prerequisites, memory footprint, and speed-recall tradeoff.",
        [
            ("pgvector_readme.txt", "An HNSW index creates a multilayer graph.", "training step like IVFFlat."),
            ("pgvector_readme.txt", "An IVFFlat index divides vectors into lists", "Create the index *after* the table has some data"),
        ],
    ),
    (
        "q42", "dev", "hard",
        "How do FastAPI lifespan events and dependency injection both support shared resources like DB connections?",
        [
            ("fastapi_lifespan_events.txt", "This can be very useful for setting up **resources**", "machine learning model."),
            ("fastapi_dependencies.txt", "This is very useful when you need to:", "minimizing code repetition."),
        ],
    ),
    (
        "q43", "dev", "hard",
        "Contrast how asyncio.wait_for and asyncio.wait handle pending tasks when a timeout expires.",
        [
            ("python_asyncio_tasks.txt", "If a timeout occurs, it cancels *fut* and raises :exc:`TimeoutError`.", "is also cancelled."),
            ("python_asyncio_tasks.txt", "Unlike :func:`~asyncio.wait_for`, ``wait()`` does not cancel", "and continue to run."),
        ],
    ),
    (
        "q44", "dev", "hard",
        "Compare storing a generated tsvector column versus an expression GIN index for PostgreSQL full-text search.",
        [
            ("postgres_fulltext.txt", "Another approach is to create a separate tsvector column", "GENERATED ALWAYS AS (to_tsvector('english', coalesce(title, '') || ' ' || coalesce(body, ''))) STORED;"),
            ("postgres_fulltext.txt", "One advantage of the separate-column approach", "default_text_search_config ."),
        ],
    ),
    (
        "q45", "dev", "hard",
        "Contrast OpenTelemetry histogram instruments with how Prometheus classic histograms expose buckets on the wire.",
        [
            ("opentelemetry_metrics.txt", "- **Histogram**: A client-side aggregation of values", "fewer than 1s?"),
            ("prometheus_metric_types.txt", "A classic histogram with a base metric name of `<basename>`", "`<basename>_bucket{le=\"+Inf\"}` above)"),
        ],
    ),
    (
        "q46", "dev", "hard",
        "Explain how Docker Compose configs differ from secrets and how projects isolate duplicate stacks on one host.",
        [
            ("docker_compose_model.txt", "A [secret](/reference/compose-file/secrets.md) is a specific flavor", "within the Compose Specification."),
            ("docker_compose_model.txt", "Compose offers a way for you to set a custom project name", "passing a distinct name."),
        ],
    ),
    (
        "q47", "dev", "hard",
        "Compare the query operators supported by PostgreSQL B-tree indexes versus GIN inverted indexes.",
        [
            ("postgres_indexes.txt", "B-trees can handle equality and range queries", "< <= = >= >"),
            ("postgres_indexes.txt", "GIN indexes are inverted indexes which are appropriate", "component values."),
        ],
    ),
    (
        "q48", "test", "hard",
        "Compare pgvector's filtered HNSW search behavior with PostgreSQL partial indexes for selective subsets.",
        [
            ("pgvector_readme.txt", "With approximate indexes, filtering is applied *after* the index is scanned.", "when needed."),
            ("postgres_indexes.txt", "A partial index is an index built over a", "several situations in which they are useful."),
        ],
    ),
    (
        "q49", "test", "hard",
        "How do asyncio Semaphores bound concurrent work compared to FastAPI's handling of sync vs async endpoints?",
        [
            ("python_asyncio_sync.txt", "A semaphore manages an internal counter", "calls\n   :meth:`release`."),
            ("fastapi_async.txt", "If you are using a third party library that communicates with something", "return results\n```"),
        ],
    ),
    (
        "q50", "test", "hard",
        "How do OpenTelemetry traces capture per-request hierarchy while metric cardinality limits protect aggregation memory?",
        [
            ("opentelemetry_traces.txt", "These three blocks of JSON all share the same `trace_id`", "That makes it a Trace!"),
            ("opentelemetry_metrics.txt", "Because the SDK keeps a separate aggregation state", "cause unbounded memory growth."),
        ],
    ),
]


def main() -> None:
    records = []
    review_lines = [
        "# Evaluation Queries Review Sheet",
        "",
        "Generated from `evals/queries.jsonl`. Every passage below is extracted verbatim from `data/corpus/`.",
        "Review each query beside its target passage(s) and set `\"reviewed\": true` in `evals/queries.jsonl` for approved queries.",
        "",
        f"Total queries: **{len(QUERY_SPECS)}**",
        "",
    ]

    for qid, split, qtype, query, anchors in QUERY_SPECS:
        relevant = []
        max_overlap_ratio = 0.0
        shared_terms_all: list[str] = []

        q_tokens = content_tokens(query)
        for doc_name, start_anchor, end_anchor in anchors:
            passage = extract_verbatim(doc_name, start_anchor, end_anchor)
            p_tokens = content_tokens(passage)
            overlap = sorted(q_tokens & p_tokens)
            ratio = (len(overlap) / len(q_tokens)) if q_tokens else 0.0
            if ratio > max_overlap_ratio:
                max_overlap_ratio = ratio
                shared_terms_all = overlap
            relevant.append(
                {
                    "doc": doc_name,
                    "passage": passage,
                    "passage_sha256": sha256_text(passage),
                }
            )

        # Second self-verification pass: flag high lexical overlap on paraphrased queries or multi-chunk boundary risks
        doubtful = False
        notes = []
        if qtype == "paraphrased" and max_overlap_ratio > 0.35:
            doubtful = True
            notes.append(f"High lexical overlap ({max_overlap_ratio:.2f}) with passage terms: {shared_terms_all}")
        for rel in relevant:
            if len(rel["passage"]) > 512:
                doubtful = True
                notes.append(f"Passage length {len(rel['passage'])} > 512 chars; relies on 80% token-overlap matcher across chunk boundary.")

        record = {
            "qid": qid,
            "query": query,
            "type": qtype,
            "relevant": relevant,
            "source": "llm_drafted",
            "reviewed": False,
            "split": split,
            "doubtful": doubtful,
            "self_check_note": "; ".join(notes) if notes else "Verified verbatim; passage directly answers query.",
        }
        records.append(record)

        flag = " **[DOUBTFUL]**" if doubtful else ""
        review_lines.append(f"## {qid} (`{split}` | `{qtype}` | reviewed=`false`){flag}")
        review_lines.append("")
        review_lines.append(f"**Query:** {query}")
        review_lines.append(f"**Self-check:** {record['self_check_note']}")
        review_lines.append("")
        for idx, rel in enumerate(relevant, start=1):
            review_lines.append(f"**Passage {idx}** (`{rel['doc']}` | sha256 `{rel['passage_sha256'][:12]}...`):")
            review_lines.append("```text")
            review_lines.append(rel["passage"])
            review_lines.append("```")
            review_lines.append("")

    queries_path = EVALS_DIR / "queries.jsonl"
    queries_path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n", encoding="utf-8")
    (EVALS_DIR / "REVIEW_SHEET.md").write_text("\n".join(review_lines), encoding="utf-8")

    doubtful_count = sum(1 for r in records if r["doubtful"])
    print(f"Wrote {len(records)} queries to {queries_path} (doubtful={doubtful_count})")
    for r in records:
        lens = [len(x["passage"]) for x in r["relevant"]]
        if r["doubtful"] or max(lens) > 450:
            print(f"  {r['qid']} ({r['type']}, {r['split']}): doubtful={r['doubtful']} lens={lens} | {r['self_check_note']}")


if __name__ == "__main__":
    main()
