import json
from pathlib import Path

path = Path("results/eval_20261128_153922_test.json")
with open(path) as f:
    data = json.load(f)

print(f"File: {path}")
for s in data["strategies"]:
    name = s["strategy"]
    o = s["overall"]
    print(f"{name:20s} | R@1: {o['recall@1']:.4f} | R@3: {o['recall@3']:.4f} | R@5: {o['recall@5']:.4f} | R@10: {o['recall@10']:.4f} | MRR: {o['mrr']:.4f} | nDCG@10: {o['ndcg@10']:.4f} | Avg: {o['avg_latency_ms']:.2f} ms | P95: {o['p95_latency_ms']:.2f} ms")
