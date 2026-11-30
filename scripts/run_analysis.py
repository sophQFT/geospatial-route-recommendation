"""計算に時間のかかる分析を実行し、結果を results/tables/ に保存する（ノートブックはこの結果を読む）。

    uv run python scripts/run_analysis.py            # すべて（約 40 分、選び方の実験は 6 並列）
    uv run python scripts/run_analysis.py sweep      # 係数の感度だけ
パート：routes / sweep / influence / selection
"""
import csv
import json
import random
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

OUT = ROOT / "results" / "tables"
OUT.mkdir(parents=True, exist_ok=True)


def write_csv(name, rows):
    with (OUT / name).open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print("saved", name, len(rows))


def setup():
    segs = {s["id"]: s for s in N.build_segments(D.OSM_ROADS, D.REGISTRY)}
    corridors = N.load_corridors(D.CORRIDORS, segs)
    cr = D.load_ratings()
    pairs = SE.make_pairs(D.load_od_points(), segs)
    return segs, corridors, cr, pairs


def part_routes(segs, corridors, cr, pairs):
    p = R.params_with()
    rated = RS.segment_ratings(segs, corridors, cr)
    neutral = RS.segment_ratings(segs, corridors, cr, use_scores=False)
    solved = SE.solve_pairs(segs, rated, pairs, p, RS.via_points(segs, corridors, cr))
    write_csv("routes_baseline.csv", SE.route_table(solved, pairs))
    routes = {k: {m: {"segs": v[m]["segs"], "coords": [[round(x, 6), round(y, 6)] for x, y in v[m]["coords"]]}
                  for m in v if not m.startswith("_")} for k, v in solved.items() if v}
    (OUT / "routes_baseline.json").write_text(json.dumps(routes, ensure_ascii=False), encoding="utf-8")
    unrated = SE.solve_pairs(segs, neutral, pairs, p)
    rows = []
    for pr in pairs:
        a, b = solved.get(pr["pair"]), unrated.get(pr["pair"])
        if a and b:
            rows.append({"pair": pr["pair"], **{f"{m}_changed_by_ratings": a[m]["segs"] != b[m]["segs"] for m in (R.RIDE, R.TOUR)}})
    write_csv("ratings_effect.csv", rows)


def part_sweep(segs, corridors, cr, pairs):
    rated = RS.segment_ratings(segs, corridors, cr)
    settings = {"baseline (γ=0.30, α=1.00)": R.params_with()}
    for g in (0.10, 0.20, 0.40, 0.50):
        settings[f"γ={g:.2f}"] = R.params_with(gamma=g)
    for a in (0.25, 0.50, 1.50, 2.00):
        settings[f"α={a:.2f}"] = R.params_with(alpha=a)
    settings["δ=0 (観光1の加算なし)"] = R.params_with(delta=0.0)
    settings["遠回り上限 1.5倍・+8分"] = R.params_with(detour={"ratio": 1.5, "plus_s": 480.0})
    settings["走行1の許容 60秒"] = R.params_with(rough_allowance={"seconds": 60.0})
    write_csv("coefficient_sweep.csv", SE.coefficient_sweep(segs, rated, pairs, settings))


def part_influence(segs, corridors, cr, pairs):
    p = R.params_with()
    neutral = RS.segment_ratings(segs, corridors, cr, use_scores=False)
    t = time.time()
    inf = SE.corridor_influence(segs, corridors, neutral, pairs, p)
    print("influence", round(time.time() - t), "s")
    rows = []
    for cid, sids in corridors.items():
        r = inf.get(cid, {"pairs_changed": 0, "pairs_reachable": 0})
        s0 = segs[sids[0]]
        rows.append({"corridor_id": cid, "area": s0["area"], "highway": s0["highway"],
                     "length_m": round(sum(segs[s]["length_m"] for s in sids)), **r,
                     "rated_by_team": bool(cr.get(cid, {}).get("scenic") or cr.get(cid, {}).get("ride"))})
    write_csv("corridor_influence.csv", rows)


_W = {}


def _init_worker():
    _W["data"] = setup()


def _selection_job(args):
    tname, truth, oname, order, budgets = args
    segs, corridors, cr, pairs = _W["data"]
    p = R.params_with()
    neutral = RS.segment_ratings(segs, corridors, cr, use_scores=False)
    key = ("full", tname)
    ref = RS.with_corridor_scores(neutral, corridors, truth)
    if key not in _W:                       # 全通り評価時の推薦は参照評価ごとに 1 回だけ解く
        _W[key] = SE.solve_pairs(segs, ref, pairs, p)
    full = _W[key]
    ref_probs = SE.reference_problems(segs, ref, pairs, p)   # メモリ節約のためジョブごとに作る
    rows = SE.selection_curve(segs, corridors, neutral, truth, order, budgets, pairs, p, full=full, ref_probs=ref_probs)
    return [{"truth": tname, "strategy": oname, **r} for r in rows]


def part_selection(segs, corridors, cr, pairs, budgets=(0, 10, 20, 40, 80, 160), n_random=5, n_truth=3, workers=6):
    """評価対象の選び方の比較。参照評価 × 選び方 の組を並列に計算する。"""
    from multiprocessing import Pool
    p = R.params_with()
    neutral = RS.segment_ratings(segs, corridors, cr, use_scores=False)
    inf = {r["corridor_id"]: r for r in csv.DictReader((OUT / "corridor_influence.csv").open(encoding="utf-8"))}
    eligible = list(corridors)
    orders = {"influence": sorted(eligible, key=lambda c: (-int(inf[c]["pairs_changed"]), -int(inf[c]["pairs_reachable"]), c))}
    use = SE.usage_counts(SE.solve_pairs(segs, neutral, pairs, p), corridors)
    orders["usage_on_unrated_routes"] = sorted(eligible, key=lambda c: (-use.get(c, 0), c))
    orders["length"] = sorted(eligible, key=lambda c: (-sum(segs[s]["length_m"] for s in corridors[c]), c))
    for i in range(n_random):
        o = list(eligible)
        random.Random(100 + i).shuffle(o)
        orders[f"random_{i}"] = o
    truths = {f"synthetic_{j}": SE.random_truth(corridors, segs, seed=j) for j in range(n_truth)}
    truths["team_ratings"] = {c: (r["scenic"] or 2, r["ride"] or (1 if any(segs[s]["highway"] == "trunk" for s in corridors[c]) else 2))
                              for c, r in cr.items() if c in corridors and (r["scenic"] or r["ride"])}
    jobs = [(t, truths[t], o, orders[o], budgets) for t in truths for o in orders]
    rows = []
    with Pool(workers, initializer=_init_worker) as pool:
        for n, part in enumerate(pool.imap_unordered(_selection_job, jobs), 1):
            rows.extend(part)
            print(f"selection {n}/{len(jobs)}", part[0]["truth"], part[0]["strategy"], flush=True)
    rows.sort(key=lambda r: (r["truth"], r["strategy"], r["k"]))
    write_csv("selection_experiment.csv", rows)


if __name__ == "__main__":
    parts = sys.argv[1:] or ["routes", "sweep", "influence", "selection"]
    data = setup()
    for part in parts:
        t = time.time()
        globals()[f"part_{part}"](*data)
        print(part, "done", round(time.time() - t), "s", flush=True)
