# Evaluation Queries Review Sheet

Generated from `evals/queries.jsonl`. Every passage below is extracted verbatim from `data/corpus/`.
Review each query beside its target passage(s) and set `"reviewed": true` in `evals/queries.jsonl` for approved queries.

Total queries: **50**

## q01 (`dev` | `keyword` | reviewed=`false`)

**Query:** How do you set hnsw.ef_search for a single query transaction in pgvector?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`pgvector_readme.txt` | sha256 `4088a90c4e9f...`):
```text
Specify the size of the dynamic candidate list for search (40 by default)

```sql
SET hnsw.ef_search = 100;
```

A higher value provides better recall at the cost of speed.

Use `SET LOCAL` inside a transaction to set it for a single query

```sql
BEGIN;
SET LOCAL hnsw.ef_search = 100;
SELECT ...
COMMIT;
```
```

## q02 (`dev` | `keyword` | reviewed=`false`)

**Query:** What happens when an OpenTelemetry metric stream exceeds its cardinality limit and emits otel.metric.overflow=true?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`opentelemetry_metrics.txt` | sha256 `36124a59b5a6...`):
```text
When the limit is reached, additional attribute combinations are not dropped
outright. Instead, their measurements are aggregated into a single **overflow
data point** identified by the attribute `otel.metric.overflow=true`.
```

## q03 (`dev` | `keyword` | reviewed=`false`)

**Query:** What does ts_rank_cd normalization option 32 do in PostgreSQL?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`postgres_fulltext.txt` | sha256 `261ad0a1a0db...`):
```text
It is important to note that the ranking functions do not use any global
information, so it is impossible to produce a fair normalization to 1% or
100% as sometimes desired. Normalization option 32
( rank/(rank+1) ) can be applied to scale all ranks
into the range zero to one, but of course this is just a cosmetic change;
it will not affect the ordering of the search results.
```

## q04 (`dev` | `keyword` | reviewed=`false`)

**Query:** What exception does asyncio.BoundedSemaphore raise if release() exceeds initial value?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`python_asyncio_sync.txt` | sha256 `4b2277461d85...`):
```text
Bounded Semaphore is a version of :class:`Semaphore` that raises
   a :exc:`ValueError` in :meth:`~Semaphore.release` if it
   increases the internal counter above the initial *value*.
```

## q05 (`dev` | `keyword` | reviewed=`false`)

**Query:** What are the four fine-grained timeout types supported by HTTPX?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`httpx_timeouts.txt` | sha256 `28f21530f966...`):
```text
There are four different types of timeouts that may occur. These are **connect**,
**read**, **write**, and **pool** timeouts.
```

## q06 (`dev` | `keyword` | reviewed=`false`)

**Query:** How does pgvector compute cosine similarity from the <=> operator?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`pgvector_readme.txt` | sha256 `3d6970eb92f5...`):
```text
For cosine similarity, use 1 - cosine distance

```sql
SELECT 1 - (embedding <=> '[3,1,2]') AS cosine_similarity FROM items;
```
```

## q07 (`dev` | `keyword` | reviewed=`false`)

**Query:** What does the <-> FOLLOWED BY operator do in a PostgreSQL tsquery?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`postgres_fulltext.txt` | sha256 `8594ebf7f392...`):
```text
Searching for phrases is possible with the help of
the <-> (FOLLOWED BY) tsquery operator, which
matches only if its arguments have matches that are adjacent and in the
given order.
```

## q08 (`dev` | `keyword` | reviewed=`false`)

**Query:** What time series does a Prometheus classic histogram expose for _bucket, _sum, and _count?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`prometheus_metric_types.txt` | sha256 `1f1b42249b18...`):
```text
A classic histogram with a base metric name of `<basename>` results in
the following time series:

  * cumulative counters for the observation buckets, exposed as
    `<basename>_bucket{le="<upper inclusive bound>"}`
  * the **total sum** of all observed values, exposed as `<basename>_sum`
  * the **count** of events that have been observed, exposed as
    `<basename>_count` (identical to `<basename>_bucket{le="+Inf"}` above)
```

## q09 (`dev` | `keyword` | reviewed=`false`)

**Query:** How does asyncio.to_thread propagate contextvars.Context to the worker thread?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`python_asyncio_tasks.txt` | sha256 `4ea01d63849c...`):
```text
Asynchronously run function *func* in a separate thread.
```

## q10 (`dev` | `keyword` | reviewed=`false`)

**Query:** What resource label does Docker Compose require to isolate project resources?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`docker_compose_model.txt` | sha256 `6655c3b9d6fd...`):
```text
A project is an individual deployment of an application specification on a platform. A project's name, set with the top-level [`name`](/reference/compose-file/version-and-name.md) attribute, is used to group
resources together and isolate them from other applications or other installation of the same Compose-specified application with distinct parameters. If you are creating resources on a platform, you must prefix resource names by project and
set the label `com.docker.compose.project`.
```

## q11 (`test` | `keyword` | reviewed=`false`)

**Query:** How does phraseto_tsquery represent gaps where stop words appeared in PostgreSQL?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`postgres_fulltext.txt` | sha256 `49666a53f634...`):
```text
There is a more general version of the FOLLOWED BY operator having the
form < N > ,
where N is an integer standing for the difference between
the positions of the matching lexemes. <1> is
the same as <-> , while <2>
allows exactly one other lexeme to appear between the matches, and so
on. The phraseto_tsquery function makes use of this
operator to construct a tsquery that can match a multi-word
phrase when some of the words are stop words.
```

## q12 (`test` | `keyword` | reviewed=`false`)

**Query:** What does SET hnsw.iterative_scan = strict_order guarantee compared to relaxed_order in pgvector?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`pgvector_readme.txt` | sha256 `60d609de6e63...`):
```text
Strict ensures results are in the exact order by distance

```sql
SET hnsw.iterative_scan = strict_order;
```

Relaxed allows results to be slightly out of order by distance, but provides better recall
```

## q13 (`test` | `keyword` | reviewed=`false`)

**Query:** What are Native Histograms with Custom Bucket boundaries (NHCB) in Prometheus?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`prometheus_metric_types.txt` | sha256 `1e617d266ba8...`):
```text
You can configure
Prometheus to ingest classic histograms into a special form of native
histograms, called Native Histograms with Custom Bucket boundaries (NHCB).
NHCBs are stored as the same composite samples as usual native histograms,
providing increased efficiency and atomic network transfers, similar to regular
native histgorms.
```

## q14 (`test` | `keyword` | reviewed=`false`)

**Query:** What does asyncio.wait_for do to the underlying future when a timeout occurs?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`python_asyncio_tasks.txt` | sha256 `b03499770e3d...`):
```text
If a timeout occurs, it cancels *fut* and raises :exc:`TimeoutError`.

   To prevent *fut* from being cancelled, wrap it in :func:`shield`.

   The function will wait until the future is actually cancelled,
   so the total wait time may exceed the *timeout*. If an exception
   happens during cancellation, it is propagated.

   If the wait is cancelled, the future *fut* is also cancelled.
```

## q15 (`test` | `keyword` | reviewed=`false`)

**Query:** How does FastAPI preserve editor autocompletion and mypy checks when using Annotated with Depends?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`fastapi_dependencies.txt` | sha256 `efb8ca69d628...`):
```text
The dependencies will keep working as expected, and the **best part** is that the **type information will be preserved**, which means that your editor will be able to keep providing you with **autocompletion**, **inline errors**, etc. The same for other tools like `mypy`.
```

## q16 (`dev` | `paraphrased` | reviewed=`false`)

**Query:** Which Python function signature should a FastAPI route use when calling a blocking SDK that has no awaitable API?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`fastapi_async.txt` | sha256 `090c4d2c4075...`):
```text
If you are using a third party library that communicates with something (a database, an API, the file system, etc.) and doesn't have support for using `await`, (this is currently the case for most database libraries), then declare your *path operation functions* as normally, with just `def`, like:

```Python hl_lines="2"
@app.get("/")
def results():
    results = some_library()
    return results
```
```

## q17 (`dev` | `paraphrased` | reviewed=`false`)

**Query:** Why is loading heavy ML weights at module import time bad for automated unit test suites?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`fastapi_lifespan_events.txt` | sha256 `208802b6a814...`):
```text
You could load it at the top level of the module/file, but that would also mean that it would **load the model** even if you are just running a simple automated test, then that test would be **slow** because it would have to wait for the model to load before being able to run an independent part of the code.
```

## q18 (`dev` | `paraphrased` | reviewed=`false`)

**Query:** Why do large FastAPI codebases extract shared Annotated type aliases for common request helpers?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`fastapi_dependencies.txt` | sha256 `2729ec35df83...`):
```text
This will be especially useful when you use it in a **large code base** where you use **the same dependencies** over and over again in **many *path operations***.
```

## q19 (`dev` | `paraphrased` | reviewed=`false`)

**Query:** What happens in Python if you invoke an async function without scheduling or awaiting its return value?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`python_asyncio_tasks.txt` | sha256 `896f1dcc873f...`):
```text
Note that simply calling a coroutine will not schedule it to
be executed::

    >>> main()
    <coroutine object main at 0x1053bb7c8>
```

## q20 (`dev` | `paraphrased` | reviewed=`false`)

**Query:** Which asyncio primitive blocks a fixed number of coroutines until every participant arrives at the same checkpoint?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`python_asyncio_sync.txt` | sha256 `ad6657be6b2d...`):
```text
A barrier is a simple synchronization primitive that allows to block until
   *parties* number of tasks are waiting on it.
   Tasks can wait on the :meth:`~Barrier.wait` method and would be blocked until
   the specified number of tasks end up waiting on :meth:`~Barrier.wait`.
   At that point all of the waiting tasks would unblock simultaneously.
```

## q21 (`dev` | `paraphrased` | reviewed=`false`)

**Query:** Why can a waiting coroutine wake up prematurely from a lock-backed state notification?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`python_asyncio_sync.txt` | sha256 `d08a254cac77...`):
```text
Note that a task *may* return from this call spuriously,
      which is why the caller should always re-check the state
      and be prepared to :meth:`~Condition.wait` again. For this reason, you may
      prefer to use :meth:`~Condition.wait_for` instead.
```

## q22 (`dev` | `paraphrased` | reviewed=`false`)

**Query:** Which pgvector index builds a multi-layer graph and does not require existing rows before creation?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`pgvector_readme.txt` | sha256 `9b9be7747dbe...`):
```text
An HNSW index creates a multilayer graph. It has better query performance than IVFFlat (in terms of speed-recall tradeoff), but has slower build times and uses more memory. Also, an index can be created without any data in the table since there isn’t a training step like IVFFlat.
```

## q23 (`dev` | `paraphrased` | reviewed=`false`)

**Query:** What PostgreSQL memory setting speeds up pgvector graph index construction when the structure fits in RAM?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`pgvector_readme.txt` | sha256 `7390fcc87899...`):
```text
Indexes build significantly faster when the graph fits into `maintenance_work_mem`

```sql
SET maintenance_work_mem = '8GB';
```

A notice is shown when the graph no longer fits

```text
NOTICE:  hnsw graph no longer fits into maintenance_work_mem after 100000 tuples
DETAIL:  Building will take significantly more time.
HINT:  Increase maintenance_work_mem to speed up builds.
```

## q24 (`dev` | `paraphrased` | reviewed=`false`)

**Query:** Why can combining a WHERE clause with an approximate vector scan yield fewer hits than requested?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`pgvector_readme.txt` | sha256 `8d6c721f1904...`):
```text
With approximate indexes, filtering is applied *after* the index is scanned. If a condition matches 10% of rows, with HNSW and the default `hnsw.ef_search` of 40, only 4 rows will match on average. For more rows, enable [iterative index scans](#iterative-index-scans), which will automatically scan more of the index when needed.
```

## q25 (`dev` | `paraphrased` | reviewed=`false`)

**Query:** What write-side penalties occur if you leave unused secondary indexes on a PostgreSQL table?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`postgres_indexes.txt` | sha256 `fe293db3b67d...`):
```text
After an index is created, the system has to keep it synchronized with the
table. This adds overhead to data manipulation operations. Indexes can
also prevent the creation of heap-only
tuples .
Therefore indexes that are seldom or never used in queries
should be removed.
```

## q26 (`dev` | `paraphrased` | reviewed=`false`)

**Query:** Which compact PostgreSQL index tracks only minimum and maximum values across contiguous physical disk page ranges?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`postgres_indexes.txt` | sha256 `fcebfbffd10e...`):
```text
BRIN indexes (a shorthand for Block Range INdexes) store summaries about
the values stored in consecutive physical block ranges of a table.
Thus, they are most effective for columns whose values are well-correlated
with the physical order of the table rows.
```

## q27 (`dev` | `paraphrased` | reviewed=`false`)

**Query:** Why does a PostgreSQL partial index fail to match queries that supply predicate bounds as prepared parameters?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`postgres_indexes.txt` | sha256 `66a263091fcd...`):
```text
Matching takes
place at query planning time, not at run time. As a result,
parameterized query clauses do not work with a partial index. For
example a prepared query with a parameter might specify
x < ? which will never imply
x < 2 for all possible values of the parameter.
```

## q28 (`dev` | `paraphrased` | reviewed=`false`)

**Query:** How does PostgreSQL stem inflected vocabulary and filter high-frequency noise when indexing prose?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`postgres_fulltext.txt` | sha256 `7d8345e0e5a6...`):
```text
For example, normalization almost always includes
folding upper-case letters to lower-case, and often involves removal
of suffixes (such as s or es in English).
This allows searches to find variant forms of the
same word, without tediously entering all the possible variants.
Also, this step typically eliminates stop words , which
are words that are so common that they are useless for searching.
```

## q29 (`dev` | `paraphrased` | reviewed=`false`)

**Query:** Why must a functional database search index hardcode its linguistic ruleset argument?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`postgres_fulltext.txt` | sha256 `e0070d119875...`):
```text
Because the two-argument version of to_tsvector was
used in the index above, only a query reference that uses the 2-argument
version of to_tsvector with the same configuration
name will use that index. That is, WHERE
to_tsvector('english', body) @@ 'a & b' can use the index,
but WHERE to_tsvector(body) @@ 'a & b' cannot.
```

## q30 (`dev` | `paraphrased` | reviewed=`false`)

**Query:** What search capabilities break when you remove positional metadata from a stored tsvector?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`postgres_fulltext.txt` | sha256 `5507c3df5d8a...`):
```text
Relevance ranking does not work as well on stripped vectors as
unstripped ones. Also,
the <-> (FOLLOWED BY) tsquery operator
will never match stripped input, since it cannot determine the
distance between lexeme occurrences.
```

## q31 (`dev` | `paraphrased` | reviewed=`false`)

**Query:** Why can't you combine pre-computed percentiles from multiple application replicas to find a global fleet tail?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`prometheus_histograms.txt` | sha256 `fa13d139aa40...`):
```text
Depending on the used algorithm, the pre-calculated quantiles are
   usually very accurate. But the calculation has a resource cost for the
   instrumented program. Also, you cannot “recalculate” the quantiles later if
   you desire another time window or another percentile, and most importantly,
   you cannot aggregate quantiles (e.g. to calculate the total 90th percentile
   latency for a service backed by multiple replicated workers).
```

## q32 (`dev` | `paraphrased` | reviewed=`false`)

**Query:** Why do negative recorded values break Prometheus rate() calculations on classic distributions?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`prometheus_histograms.txt` | sha256 `3b13e8acd34f...`):
```text
However, if negative observations are in the mix, the sum of
observations may also go down, breaking assumptions made by PromQL. Such a drop
would erroneously be considered a counter reset in the
`rate(http_request_duration_seconds_sum[5m])` calculation above, throwing off
the result.
```

## q33 (`dev` | `paraphrased` | reviewed=`false`)

**Query:** Which Prometheus instrumentation primitive tracks fluctuating levels like active in-flight tasks?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`prometheus_metric_types.txt` | sha256 `061cb9e5cafb...`):
```text
A _gauge_ is a metric that represents a single numerical value that can
arbitrarily go up and down.

Gauges are typically used for measured values like temperatures or current
memory usage, but also "counts" that can go up and down, like the number of
concurrent requests.
```

## q34 (`test` | `paraphrased` | reviewed=`false`)

**Query:** How do telemetry systems reconstruct the parent-child call tree of operations across an execution path?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`opentelemetry_traces.txt` | sha256 `eae7a1de85ca...`):
```text
This span encapsulates specific tasks, like saying greetings, and its parent is
the `hello` span. Note that it shares the same `trace_id` as the root span,
indicating it's a part of the same trace. Additionally, it has a `parent_id`
that matches the `span_id` of the `hello` span.
```

## q35 (`test` | `paraphrased` | reviewed=`false`)

**Query:** Why do unbounded identifiers such as customer handles or endpoint paths exhaust telemetry RAM?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`opentelemetry_metrics.txt` | sha256 `51f466cb34b0...`):
```text
Because the SDK keeps a separate aggregation state (a data
point) in memory for each unique combination, cardinality drives the memory cost
of metrics. Unlike logs, this cost scales with the number of distinct attribute
combinations rather than with request volume, so high-cardinality attributes,
such as user IDs or raw URL paths, can cause unbounded memory growth.
```

## q36 (`test` | `paraphrased` | reviewed=`false`)

**Query:** Which telemetry metadata layer remains attached to overflow data points when measurement labels are dropped?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`opentelemetry_metrics.txt` | sha256 `b3008b8d1b2a...`):
```text
Values in Resource and instrumentation scope attributes are recorded on every
data point, including the overflow one, so they remain reliably queryable even
during overflow.
```

## q37 (`test` | `paraphrased` | reviewed=`false`)

**Query:** When layering container definitions, how are sequences combined differently from nested mappings?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`docker_compose_model.txt` | sha256 `24725bc5c3f0...`):
```text
Simple attributes and maps get overridden by the highest order Compose file, lists get merged by appending.
```

## q38 (`test` | `paraphrased` | reviewed=`false`)

**Query:** How do one-off tasks like schema migrations behave differently from persistent containers in the Compose model?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`docker_compose_model.txt` | sha256 `d54016556901...`):
```text
One-shot work that runs to completion, rather than staying up like a service, is defined as a [job](/reference/compose-file/jobs.md). The Specification defines a dedicated jobs concept for workloads such as database migrations and backups, which run on demand or on a cron schedule. Docker Engine records the state and exit code of each run, so the result survives the removal of the container.
```

## q39 (`test` | `paraphrased` | reviewed=`false`)

**Query:** How do you configure a generous TCP dial deadline while keeping stricter limits on reading HTTP chunks?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`httpx_timeouts.txt` | sha256 `a6903cb87e42...`):
```text
# A client with a 60s timeout for connecting, and a 10s timeout elsewhere.
timeout = httpx.Timeout(10.0, connect=60.0)
client = httpx.Client(timeout=timeout)
```

## q40 (`test` | `paraphrased` | reviewed=`false`)

**Query:** Why does cooperative I/O concurrency outperform sequential blocking for web APIs even without extra CPU cores?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`fastapi_async.txt` | sha256 `43872d2a4c39...`):
```text
This is the case for most of the web applications.

Many, many users, but your server is waiting 🕙 for their not-so-good connection to send their requests.

And then waiting 🕙 again for the responses to come back.

This "waiting" 🕙 is measured in microseconds, but still, summing it all, it's a lot of waiting in the end.

That's why it makes a lot of sense to use asynchronous ⏸🔀⏯ code for web APIs.
```

## q41 (`dev` | `hard` | reviewed=`false`)

**Query:** Compare how pgvector HNSW and IVFFlat indexes differ in build prerequisites, memory footprint, and speed-recall tradeoff.
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`pgvector_readme.txt` | sha256 `9b9be7747dbe...`):
```text
An HNSW index creates a multilayer graph. It has better query performance than IVFFlat (in terms of speed-recall tradeoff), but has slower build times and uses more memory. Also, an index can be created without any data in the table since there isn’t a training step like IVFFlat.
```

**Passage 2** (`pgvector_readme.txt` | sha256 `0f0c58bb0944...`):
```text
An IVFFlat index divides vectors into lists, and then searches a subset of those lists that are closest to the query vector. It has faster build times and uses less memory than HNSW, but has lower query performance (in terms of speed-recall tradeoff).

Three keys to achieving good recall are:

1. Create the index *after* the table has some data
```

## q42 (`dev` | `hard` | reviewed=`false`)

**Query:** How do FastAPI lifespan events and dependency injection both support shared resources like DB connections?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`fastapi_lifespan_events.txt` | sha256 `5c54fafbd592...`):
```text
This can be very useful for setting up **resources** that you need to use for the whole app, and that are **shared** among requests, and/or that you need to **clean up** afterwards. For example, a database connection pool, or loading a shared machine learning model.
```

**Passage 2** (`fastapi_dependencies.txt` | sha256 `58a030be5d98...`):
```text
This is very useful when you need to:

* Have shared logic (the same code logic again and again).
* Share database connections.
* Enforce security, authentication, role requirements, etc.
* And many other things...

All these, while minimizing code repetition.
```

## q43 (`dev` | `hard` | reviewed=`false`)

**Query:** Contrast how asyncio.wait_for and asyncio.wait handle pending tasks when a timeout expires.
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`python_asyncio_tasks.txt` | sha256 `b03499770e3d...`):
```text
If a timeout occurs, it cancels *fut* and raises :exc:`TimeoutError`.

   To prevent *fut* from being cancelled, wrap it in :func:`shield`.

   The function will wait until the future is actually cancelled,
   so the total wait time may exceed the *timeout*. If an exception
   happens during cancellation, it is propagated.

   If the wait is cancelled, the future *fut* is also cancelled.
```

**Passage 2** (`python_asyncio_tasks.txt` | sha256 `8f78462a4815...`):
```text
Unlike :func:`~asyncio.wait_for`, ``wait()`` does not cancel the
   futures when a timeout occurs.

   If ``wait()`` is cancelled, the futures in *fs* are not cancelled
   and continue to run.
```

## q44 (`dev` | `hard` | reviewed=`false`)

**Query:** Compare storing a generated tsvector column versus an expression GIN index for PostgreSQL full-text search.
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`postgres_fulltext.txt` | sha256 `f8a79655b2d3...`):
```text
Another approach is to create a separate tsvector column
to hold the output of to_tsvector . To keep this
column automatically up to date with its source data, use a stored
generated column. This example is a
concatenation of title and body ,
using coalesce to ensure that one field will still be
indexed when the other is NULL :
ALTER TABLE pgweb
ADD COLUMN textsearchable_index_col tsvector
GENERATED ALWAYS AS (to_tsvector('english', coalesce(title, '') || ' ' || coalesce(body, ''))) STORED;
```

**Passage 2** (`postgres_fulltext.txt` | sha256 `47a141b3b179...`):
```text
One advantage of the separate-column approach over an expression index
is that it is not necessary to explicitly specify the text search
configuration in queries in order to make use of the index. As shown
in the example above, the query can depend on
default_text_search_config .
```

## q45 (`dev` | `hard` | reviewed=`false`)

**Query:** Contrast OpenTelemetry histogram instruments with how Prometheus classic histograms expose buckets on the wire.
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`opentelemetry_metrics.txt` | sha256 `be3d12614054...`):
```text
- **Histogram**: A client-side aggregation of values, such as request latencies.
  A histogram is a good choice if you are interested in value statistics. For
  example: How many requests take fewer than 1s?
```

**Passage 2** (`prometheus_metric_types.txt` | sha256 `1f1b42249b18...`):
```text
A classic histogram with a base metric name of `<basename>` results in
the following time series:

  * cumulative counters for the observation buckets, exposed as
    `<basename>_bucket{le="<upper inclusive bound>"}`
  * the **total sum** of all observed values, exposed as `<basename>_sum`
  * the **count** of events that have been observed, exposed as
    `<basename>_count` (identical to `<basename>_bucket{le="+Inf"}` above)
```

## q46 (`dev` | `hard` | reviewed=`false`)

**Query:** Explain how Docker Compose configs differ from secrets and how projects isolate duplicate stacks on one host.
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`docker_compose_model.txt` | sha256 `07de616f7778...`):
```text
A [secret](/reference/compose-file/secrets.md) is a specific flavor of configuration data for sensitive data that should not be exposed without security considerations. Secrets are made available to services as files mounted into their containers, but the platform-specific resources to provide sensitive data are specific enough to deserve a distinct concept and definition within the Compose Specification.
```

**Passage 2** (`docker_compose_model.txt` | sha256 `9896c078d5c9...`):
```text
Compose offers a way for you to set a custom project name and override this name, so that the same `compose.yaml` file can be deployed twice on the same infrastructure, without changes, by just passing a distinct name.
```

## q47 (`dev` | `hard` | reviewed=`false`)

**Query:** Compare the query operators supported by PostgreSQL B-tree indexes versus GIN inverted indexes.
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`postgres_indexes.txt` | sha256 `9abfb2f074ec...`):
```text
B-trees can handle equality and range queries on data that can be sorted
into some ordering.
In particular, the PostgreSQL query planner
will consider using a B-tree index whenever an indexed column is
involved in a comparison using one of these operators:
< <= = >= >
```

**Passage 2** (`postgres_indexes.txt` | sha256 `f026ad407c9b...`):
```text
GIN indexes are inverted indexes which are appropriate for
data values that contain multiple component values, such as arrays. An
inverted index contains a separate entry for each component value, and
can efficiently handle queries that test for the presence of specific
component values.
```

## q48 (`test` | `hard` | reviewed=`false`)

**Query:** Compare pgvector's filtered HNSW search behavior with PostgreSQL partial indexes for selective subsets.
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`pgvector_readme.txt` | sha256 `8d6c721f1904...`):
```text
With approximate indexes, filtering is applied *after* the index is scanned. If a condition matches 10% of rows, with HNSW and the default `hnsw.ef_search` of 40, only 4 rows will match on average. For more rows, enable [iterative index scans](#iterative-index-scans), which will automatically scan more of the index when needed.
```

**Passage 2** (`postgres_indexes.txt` | sha256 `67c4c625a20f...`):
```text
A partial index is an index built over a
subset of a table; the subset is defined by a conditional
expression (called the predicate of the
partial index). The index contains entries only for those table
rows that satisfy the predicate. Partial indexes are a specialized
feature, but there are several situations in which they are useful.
```

## q49 (`test` | `hard` | reviewed=`false`)

**Query:** How do asyncio Semaphores bound concurrent work compared to FastAPI's handling of sync vs async endpoints?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`python_asyncio_sync.txt` | sha256 `e8e3d685246e...`):
```text
A semaphore manages an internal counter which is decremented by each
   :meth:`acquire` call and incremented by each :meth:`release` call.
   The counter can never go below zero; when :meth:`acquire` finds
   that it is zero, it blocks, waiting until some task calls
   :meth:`release`.
```

**Passage 2** (`fastapi_async.txt` | sha256 `090c4d2c4075...`):
```text
If you are using a third party library that communicates with something (a database, an API, the file system, etc.) and doesn't have support for using `await`, (this is currently the case for most database libraries), then declare your *path operation functions* as normally, with just `def`, like:

```Python hl_lines="2"
@app.get("/")
def results():
    results = some_library()
    return results
```
```

## q50 (`test` | `hard` | reviewed=`false`)

**Query:** How do OpenTelemetry traces capture per-request hierarchy while metric cardinality limits protect aggregation memory?
**Self-check:** Verified verbatim; passage directly answers query.

**Passage 1** (`opentelemetry_traces.txt` | sha256 `6926a305023d...`):
```text
These three blocks of JSON all share the same `trace_id`, and the `parent_id`
field represents a hierarchy. That makes it a Trace!
```

**Passage 2** (`opentelemetry_metrics.txt` | sha256 `51f466cb34b0...`):
```text
Because the SDK keeps a separate aggregation state (a data
point) in memory for each unique combination, cardinality drives the memory cost
of metrics. Unlike logs, this cost scales with the number of distinct attribute
combinations rather than with request volume, so high-cardinality attributes,
such as user IDs or raw URL paths, can cause unbounded memory growth.
```
