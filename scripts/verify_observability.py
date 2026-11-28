"""Verify end-to-end observability across Backend, Prometheus, Tempo, and Grafana."""

import argparse
import os
import sys
import time

import httpx

REQUIRED_METRICS = [
    "rag_http_requests_total",
    "rag_queries_total",
    "rag_query_latency_seconds_bucket",
    "rag_embedding_latency_seconds_bucket",
    "rag_retrieval_latency_seconds_bucket",
    "rag_reranking_latency_seconds_bucket",
    "rag_generation_latency_seconds_bucket",
    "rag_retrieved_documents_count_bucket",
    "rag_active_queries",
]

REQUIRED_ALERTS = {"RAGBackendDown", "RAGHighErrorRate", "RAGHighP95Latency"}
EXPECTED_SPAN_SUBSTRINGS = {"rag_pipeline", "retrieve", "embed_query", "build_prompt", "llm_generate"}


def _decode_otlp_traces(trace_json: dict) -> list[dict]:
    spans = []
    for batch in trace_json.get("batches", []):
        for scope_spans in batch.get("scopeSpans", []):
            for sp in scope_spans.get("spans", []):
                spans.append(
                    {
                        "name": sp.get("name", ""),
                        "span_id": sp.get("spanId", ""),
                        "parent_span_id": sp.get("parentSpanId", ""),
                    }
                )
    return spans


def generate_traffic(client: httpx.Client, backend_url: str, api_key: str) -> list[str]:
    headers = {"X-API-Key": api_key, "X-Bypass-Cache": "true"} if api_key else {"X-Bypass-Cache": "true"}
    trace_ids: list[str] = []
    for strat in ("vector-similarity", "hybrid-search", "reranking"):
        r = client.post(
            f"{backend_url.rstrip('/')}/api/v1/query",
            headers=headers,
            json={"question": "How does pgvector HNSW indexing work?", "strategy": strat, "top_k": 3},
            timeout=60.0,
        )
        if r.status_code != 200:
            raise RuntimeError(f"Traffic generation failed ({strat}): {r.status_code} {r.text}")
        tid = r.json().get("trace_id")
        if tid:
            trace_ids.append(tid)
        time.sleep(1.5)
    print(f"Generated 3 live queries across strategies (trace_ids={trace_ids})")
    return trace_ids


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify Prometheus, Tempo, and Grafana observability")
    parser.add_argument("--backend-url", default=os.environ.get("RAGOPS_BASE_URL", "http://localhost:8000"))
    parser.add_argument("--prometheus-url", default=os.environ.get("PROMETHEUS_URL", "http://localhost:9090"))
    parser.add_argument("--tempo-url", default=os.environ.get("TEMPO_URL", "http://localhost:3200"))
    parser.add_argument("--grafana-url", default=os.environ.get("GRAFANA_URL", "http://localhost:3001"))
    parser.add_argument("--grafana-user", default=os.environ.get("GF_SECURITY_ADMIN_USER", "admin"))
    parser.add_argument("--grafana-pass", default=os.environ.get("GF_SECURITY_ADMIN_PASSWORD", "admin"))
    parser.add_argument("--api-key", default=os.environ.get("API_KEY", ""))
    parser.add_argument("--generate-traffic", action="store_true")
    parser.add_argument("--wait-seconds", type=int, default=18)
    args = parser.parse_args()

    failures: list[str] = []

    with httpx.Client(trust_env=False, timeout=20.0) as client:
        if args.generate_traffic:
            generate_traffic(client, args.backend_url, args.api_key)
            print(f"Waiting {args.wait_seconds}s for Prometheus scrape + OTel batch export...")
            time.sleep(args.wait_seconds)

        # 1. Prometheus targets, rules, and metrics
        print("\n[1/3] Checking Prometheus...")
        r = client.get(f"{args.prometheus_url.rstrip('/')}/api/v1/targets")
        if r.status_code != 200:
            failures.append(f"Prometheus /api/v1/targets returned {r.status_code}")
        else:
            active = r.json().get("data", {}).get("activeTargets", [])
            rag_targets = [t for t in active if t.get("labels", {}).get("job") == "rag-platform"]
            if not rag_targets or rag_targets[0].get("health") != "up":
                failures.append(f"Prometheus target rag-platform is not UP: {rag_targets}")
            else:
                print(f"  Target rag-platform: health={rag_targets[0]['health']}")

        r_rules = client.get(f"{args.prometheus_url.rstrip('/')}/api/v1/rules")
        if r_rules.status_code != 200:
            failures.append(f"Prometheus /api/v1/rules returned {r_rules.status_code}")
        else:
            found_alerts = set()
            for grp in r_rules.json().get("data", {}).get("groups", []):
                for rule in grp.get("rules", []):
                    found_alerts.add(rule.get("name"))
            missing_alerts = REQUIRED_ALERTS - found_alerts
            if missing_alerts:
                failures.append(f"Missing Prometheus alert rules: {sorted(missing_alerts)}")
            else:
                print(f"  Alert rules loaded: {sorted(REQUIRED_ALERTS)}")

        for metric in REQUIRED_METRICS:
            rm = client.get(f"{args.prometheus_url.rstrip('/')}/api/v1/query", params={"query": metric})
            if rm.status_code != 200:
                failures.append(f"Prometheus query failed for {metric}: {rm.status_code}")
                continue
            res = rm.json().get("data", {}).get("result", [])
            if not res:
                failures.append(f"Prometheus metric '{metric}' has 0 samples")
            else:
                print(f"  Metric {metric}: {len(res)} series")

        # 2. Tempo trace search & parent/child span tree
        print("\n[2/3] Checking Tempo traces...")
        rt = client.get(
            f"{args.tempo_url.rstrip('/')}/api/search",
            params={"tags": "service.name=rag-platform", "limit": 10},
        )
        if rt.status_code != 200:
            failures.append(f"Tempo /api/search returned {rt.status_code}: {rt.text}")
        else:
            traces = rt.json().get("traces", [])
            if not traces:
                failures.append("Tempo returned 0 traces for service.name=rag-platform")
            else:
                print(f"  Found {len(traces)} recent traces in Tempo")
                matched_full_trace = False
                for t in traces[:5]:
                    tid = t["traceID"]
                    tr = client.get(f"{args.tempo_url.rstrip('/')}/api/traces/{tid}")
                    if tr.status_code != 200:
                        continue
                    spans = _decode_otlp_traces(tr.json())
                    span_names = {s["name"] for s in spans}
                    has_children = any(s["parent_span_id"] for s in spans)
                    if EXPECTED_SPAN_SUBSTRINGS.issubset(span_names) and has_children:
                        matched_full_trace = True
                        print(f"  Verified trace {tid}: spans={sorted(span_names)} (total={len(spans)}, hierarchical={has_children})")
                        break
                if not matched_full_trace:
                    failures.append(
                        f"No Tempo trace contained all expected spans {sorted(EXPECTED_SPAN_SUBSTRINGS)} with parent/child links"
                    )

        # 3. Grafana datasources & dashboard
        print("\n[3/3] Checking Grafana provisioning...")
        auth = (args.grafana_user, args.grafana_pass)
        rd = client.get(f"{args.grafana_url.rstrip('/')}/api/datasources", auth=auth)
        if rd.status_code != 200:
            failures.append(f"Grafana /api/datasources returned {rd.status_code}")
        else:
            ds_list = rd.json()
            uids = {ds["uid"]: ds for ds in ds_list}
            for req_uid in ("prometheus", "tempo"):
                if req_uid not in uids:
                    failures.append(f"Grafana datasource '{req_uid}' not provisioned")
                    continue
                rh = client.get(f"{args.grafana_url.rstrip('/')}/api/datasources/uid/{req_uid}/health", auth=auth)
                if rh.status_code == 404 and "not implemented" in rh.text.lower():
                    # Core Tempo datasource in Grafana does not implement health check endpoint
                    print(f"  Datasource {req_uid}: provisioned (health endpoint not implemented by plugin)")
                elif rh.status_code != 200 or rh.json().get("status") != "OK":
                    failures.append(f"Grafana datasource '{req_uid}' unhealthy: {rh.status_code} {rh.text}")
                else:
                    print(f"  Datasource {req_uid}: {rh.json().get('status')} - {rh.json().get('message')}")

        rdash = client.get(f"{args.grafana_url.rstrip('/')}/api/dashboards/uid/rag-platform-overview", auth=auth)
        if rdash.status_code != 200:
            failures.append(f"Grafana dashboard 'rag-platform-overview' missing: {rdash.status_code}")
        else:
            panels = rdash.json().get("dashboard", {}).get("panels", [])
            print(f"  Dashboard 'rag-platform-overview': provisioned with {len(panels)} panels")

    if failures:
        print("\nOBSERVABILITY VERIFICATION FAILED:")
        for f in failures:
            print(f"  - {f}")
        sys.exit(1)

    print("\nOBSERVABILITY VERIFICATION PASSED.")


if __name__ == "__main__":
    main()
