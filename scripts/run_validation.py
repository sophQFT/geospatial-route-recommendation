"""アルゴリズムの検証を実行し、結果を results/tables/validation_summary.json に保存する（約 5〜10 分）。

    uv run python scripts/run_validation.py

1. 全列挙との照合：時間の上限内で同じ交差点を再訪しない経路を全列挙できた組について、
   最短時間・走行快適・観光優先の最小値がアルゴリズムの解と一致するか
2. 推薦経路が同じ交差点を再訪しないか（全列挙の対象範囲に含まれるか）
3. 制約・費用の再計算：(C1)・(C2)・推薦除外、費用の式
4. 枝刈りの有無で推薦経路が変わらないか
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import data_loader as D  # noqa: E402
import network as N  # noqa: E402
import road_scoring as RS  # noqa: E402
import routing as R  # noqa: E402
import sensitivity as SE  # noqa: E402
import validation as V  # noqa: E402


def main():
    segs = {s["id"]: s for s in N.build_segments(D.OSM_ROADS, D.REGISTRY)}
    corridors = N.load_corridors(D.CORRIDORS, segs)
    cr = D.load_ratings()
    ratings = RS.segment_ratings(segs, corridors, cr)
    pairs = SE.make_pairs(D.load_od_points(), segs)
    p = R.params_with()
    excluded = {sid for sid, r in ratings.items() if r["exclude"]}
    out = {"pairs": len(pairs)}

    t = time.time()
    enum = [V.check_pair(R.RoutingProblem(segs, ratings, pr["o"], pr["g"]), p, 200_000, 2_000_000) for pr in pairs]
    done = [e for e in enum if e]
    out["enumeration"] = {
        "enumerated_pairs": len(done), "routes": sum(e["routes_enumerated"] for e in done),
        "shortest_match": sum(e["shortest_ok"] for e in done), "ride_match": sum(e["ride_ok"] for e in done),
        "tour_match": sum(e["tour_ok"] for e in done),
        "max_abs_diff_s": max(max(abs(e["ride_brute"] - e["ride_algo"]), abs(e["tour_brute"] - e["tour_algo"])) for e in done),
        "seconds": round(time.time() - t)}

    checks = {"revisit": 0, "c1": 0, "c2": 0, "excluded_ok": 0, "formula_ok": 0, "not_worse": 0}
    max_err = 0.0
    for pr in pairs:
        prob = R.RoutingProblem(segs, ratings, pr["o"], pr["g"])
        res = R.recommend(prob, p)
        for m in ("shortest", "ride", "tour"):
            path, mt = res[m]["path"], res[m]["metrics"]
            nodes = [prob.arcs[i].v for i in path]
            checks["revisit"] += len(nodes) != len(set(nodes))
            checks["excluded_ok"] += not (set(prob.segment_ids(path)) & excluded)
            if m == "shortest":
                continue
            checks["c1"] += mt["time_s"] <= res["_limit_s"] + 1e-6
            checks["not_worse"] += res[m]["cost"] <= prob.path_cost(res["shortest"]["path"], p, m) + 1e-9
            if m == "ride":
                j = mt["time_s"] + p["g_ride"][1] * mt["R1_s"] + p["g_ride"][3] * mt["R3_s"]
            else:
                checks["c2"] += mt["R1_s"] <= res["_cap_s"] + 1e-6
                j = mt["time_s"] + p["g_tour"][1] * mt["S1_s"] + p["g_tour"][3] * mt["S3_s"]
            max_err = max(max_err, abs(j - res[m]["cost"]))
            checks["formula_ok"] += abs(j - res[m]["cost"]) < 1e-6
    out["checks"] = {**checks, "routes_all_modes": 3 * len(pairs), "routes_ride_tour": 2 * len(pairs),
                     "routes_tour": len(pairs), "formula_max_abs_err": max_err}

    a = SE.solve_pairs(segs, ratings, pairs, p, prune=True)
    b = SE.solve_pairs(segs, ratings, pairs, p, prune=False)
    out["pruning_identical"] = sum(a[k][m]["segs"] == b[k][m]["segs"] for k in a for m in ("shortest", "ride", "tour"))
    path = ROOT / "results" / "tables" / "validation_summary.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
