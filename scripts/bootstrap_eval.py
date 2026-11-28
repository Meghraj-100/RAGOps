import json
import numpy as np

def analyze(json_path):
    print(f"\n=======================================================")
    print(f"ANALYSIS FOR: {json_path}")
    print(f"=======================================================")
    with open(json_path) as f:
        data = json.load(f)

    strat_map = {s["strategy"]: {q["qid"]: q for q in s["per_query"]} for s in data["strategies"]}
    qids = list(strat_map["vector-similarity"].keys())
    
    vec_rrs = np.array([strat_map["vector-similarity"][q]["mrr"] for q in qids])
    hyb_rrs = np.array([strat_map["hybrid-search"][q]["mrr"] for q in qids])
    rer_rrs = np.array([strat_map["reranking"][q]["mrr"] for q in qids])

    vec_r5 = np.array([strat_map["vector-similarity"][q]["recall@5"] for q in qids])
    hyb_r5 = np.array([strat_map["hybrid-search"][q]["recall@5"] for q in qids])
    rer_r5 = np.array([strat_map["reranking"][q]["recall@5"] for q in qids])

    print("\n--- Per-Query Reciprocal Ranks (15 queries) ---")
    print(f"{'QID':<6} | {'Vector RR':<10} | {'Hybrid RR':<10} | {'Rerank RR':<10}")
    print("-" * 45)
    for q in qids:
        v = strat_map['vector-similarity'][q]['mrr']
        h = strat_map['hybrid-search'][q]['mrr']
        r = strat_map['reranking'][q]['mrr']
        print(f"{q:<6} | {v:<10.4f} | {h:<10.4f} | {r:<10.4f}")

    print("\n--- Head-to-Head Counts ---")
    h_gt_v = int(np.sum(hyb_rrs > vec_rrs))
    h_eq_v = int(np.sum(hyb_rrs == vec_rrs))
    h_lt_v = int(np.sum(hyb_rrs < vec_rrs))
    print(f"Hybrid vs Vector:    Hybrid > Vector: {h_gt_v}, Equal: {h_eq_v}, Hybrid < Vector: {h_lt_v}")

    r_gt_v = int(np.sum(rer_rrs > vec_rrs))
    r_eq_v = int(np.sum(rer_rrs == vec_rrs))
    r_lt_v = int(np.sum(rer_rrs < vec_rrs))
    print(f"Reranking vs Vector: Rerank > Vector: {r_gt_v}, Equal: {r_eq_v}, Rerank < Vector: {r_lt_v}")

    print("\n--- Paired Bootstrap (10,000 resamples, seed=42) ---")
    rng = np.random.default_rng(42)
    n = len(qids)
    B = 10000
    indices = rng.integers(0, n, size=(B, n))

    # Hybrid - Vector
    diff_hyb_vec = hyb_rrs - vec_rrs
    boot_diff_hyb = np.mean(diff_hyb_vec[indices], axis=1)
    ci_hyb = (np.percentile(boot_diff_hyb, 2.5), np.percentile(boot_diff_hyb, 97.5))
    obs_diff_hyb = np.mean(hyb_rrs) - np.mean(vec_rrs)
    print(f"MRR(Hybrid) - MRR(Vector):")
    print(f"  Observed Diff: {obs_diff_hyb:+.4f} ({np.mean(hyb_rrs):.4f} vs {np.mean(vec_rrs):.4f})")
    print(f"  95% CI: [{ci_hyb[0]:+.4f}, {ci_hyb[1]:+.4f}]")
    print(f"  Includes 0: {ci_hyb[0] <= 0 <= ci_hyb[1]}")

    # Reranking - Vector
    diff_rer_vec = rer_rrs - vec_rrs
    boot_diff_rer = np.mean(diff_rer_vec[indices], axis=1)
    ci_rer = (np.percentile(boot_diff_rer, 2.5), np.percentile(boot_diff_rer, 97.5))
    obs_diff_rer = np.mean(rer_rrs) - np.mean(vec_rrs)
    print(f"MRR(Rerank) - MRR(Vector):")
    print(f"  Observed Diff: {obs_diff_rer:+.4f} ({np.mean(rer_rrs):.4f} vs {np.mean(vec_rrs):.4f})")
    print(f"  95% CI: [{ci_rer[0]:+.4f}, {ci_rer[1]:+.4f}]")
    print(f"  Includes 0: {ci_rer[0] <= 0 <= ci_rer[1]}")

    print("\n--- Recall@5 Comparison ---")
    print(f"  Vector Recall@5:    {np.mean(vec_r5):.4f}")
    print(f"  Hybrid Recall@5:    {np.mean(hyb_r5):.4f}")
    print(f"  Reranking Recall@5: {np.mean(rer_r5):.4f}")
    print(f"  Reranking improves Recall@5 over Vector: {np.mean(rer_r5) > np.mean(vec_r5)} (Difference: {np.mean(rer_r5) - np.mean(vec_r5):+.4f})")

analyze("results/eval_20261128_153922_test.json")
analyze("results/eval_20261128_183627_test_final.json")
