import json

with open("results/latency_summary_20261128_154044.json") as f:
    bench = json.load(f)

bench_map = {(b["strategy"], b["concurrency"]): b for b in bench["retrieval_benchmarks"]}

vec_p50 = bench_map[("vector-similarity", 1)]["p50_ms"]
rer_p50 = bench_map[("reranking", 1)]["p50_ms"]
ratio_p50 = rer_p50 / vec_p50

vec_p95 = bench_map[("vector-similarity", 1)]["p95_ms"]
rer_p95 = bench_map[("reranking", 1)]["p95_ms"]
ratio_p95 = rer_p95 / vec_p95

with open("results/eval_20261128_153922_test.json") as f:
    eval1 = json.load(f)
eval_map1 = {s["strategy"]: s["overall"] for s in eval1["strategies"]}
eval_ratio1 = eval_map1["reranking"]["avg_latency_ms"] / eval_map1["vector-similarity"]["avg_latency_ms"]

with open("results/eval_20261128_183627_test_final.json") as f:
    eval2 = json.load(f)
eval_map2 = {s["strategy"]: s["overall"] for s in eval2["strategies"]}
eval_ratio2 = eval_map2["reranking"]["avg_latency_ms"] / eval_map2["vector-similarity"]["avg_latency_ms"]

print(f"Benchmark c=1 P50: Vector={vec_p50:.2f} ms, Reranking={rer_p50:.2f} ms -> Ratio={ratio_p50:.2f}x (~{round(ratio_p50)}x)")
print(f"Benchmark c=1 P95: Vector={vec_p95:.2f} ms, Reranking={rer_p95:.2f} ms -> Ratio={ratio_p95:.2f}x (~{round(ratio_p95)}x)")
print(f"Eval (153922) Avg: Vector={eval_map1['vector-similarity']['avg_latency_ms']:.2f} ms, Reranking={eval_map1['reranking']['avg_latency_ms']:.2f} ms -> Ratio={eval_ratio1:.2f}x (~{round(eval_ratio1)}x)")
print(f"Eval (183627) Avg: Vector={eval_map2['vector-similarity']['avg_latency_ms']:.2f} ms, Reranking={eval_map2['reranking']['avg_latency_ms']:.2f} ms -> Ratio={eval_ratio2:.2f}x (~{round(eval_ratio2)}x)")
