"""出発地・目的地の組をまとめて解く処理と、感度分析・評価対象の選定の実験。"""
from __future__ import annotations

import math
import random
from collections import Counter, defaultdict

import network as N
import road_scoring as RS
import routing as R

MODES = (R.SHORTEST, R.RIDE, R.TOUR)


# ---------------------------------------------------------------- 組の作成と一括計算
def make_pairs(od_points: dict, segments: dict, max_km: float = 3.0, min_km: float = 0.3) -> list[dict]:
    """交通拠点（hub）→ 観光地点（spot）の片道の組。同じ範囲（本土／答志島）で直線距離 min_km〜max_km。"""
    hubs = {k: v for k, v in od_points.items() if v["kind"] == "hub"}
    spots = {k: v for k, v in od_points.items() if v["kind"] == "spot"}
    snapped = {k: N.snap(segments, v["lon"], v["lat"]) for k, v in od_points.items()}
    pairs = []
    for hk, h in hubs.items():
        hx, hy = N.TO_M(h["lon"], h["lat"])
        for sk, s in spots.items():
            if h["area"] != s["area"]:
                continue
            sx, sy = N.TO_M(s["lon"], s["lat"])
            d = math.hypot(sx - hx, sy - hy) / 1000
            if not (min_km <= d <= max_km):
                continue
            o, g = snapped[hk], snapped[sk]
            if o[0] == g[0] and abs(o[1] - g[1]) < 5:
                continue
            pairs.append({"pair": f"{hk}-{sk}", "origin": hk, "dest": sk, "area": h["area"], "straight_km": round(d, 2),
                          "o": o, "g": g})
    return pairs


def solve_pairs(segments: dict, ratings: dict, pairs: list[dict], p: dict, via_points: dict | None = None,
                prune: bool = True) -> dict:
    """全組を解き {pair: {mode: {"segs", "metrics", "cost"}}} を返す。到達不能の組は None。"""
    out = {}
    for pr in pairs:
        prob = R.RoutingProblem(segments, ratings, pr["o"], pr["g"])
        base = prob.shortest(p)
        if base is None:
            out[pr["pair"]] = None
            continue
        if prune:
            prob.prune(prob.limits(base, p)[0], p)
        res = R.recommend(prob, p, via_points)
        out[pr["pair"]] = {m: {"segs": tuple(prob.arcs[i].seg for i in v["path"]), "path": tuple(v["path"]),
                               "metrics": v["metrics"], "cost": v["cost"], "coords": prob.coords(v["path"])}
                           for m, v in res.items() if not m.startswith("_")}
        out[pr["pair"]]["_limit_s"] = res["_limit_s"]
        out[pr["pair"]]["_via_used"] = res.get("_via_used")
    return out


def route_table(solved: dict, pairs: list[dict]) -> list[dict]:
    rows = []
    for pr in pairs:
        r = solved.get(pr["pair"])
        if not r:
            continue
        for mode in [m for m in r if not m.startswith("_")]:
            m = r[mode]["metrics"]
            rows.append({"pair": pr["pair"], "origin": pr["origin"], "dest": pr["dest"], "area": pr["area"], "mode": mode,
                         "time_s": round(m["time_s"], 1), "length_m": round(m["length_m"]), "turns": m["turns"],
                         "S3_s": round(m["S3_s"], 1), "S1_s": round(m["S1_s"], 1), "R1_s": round(m["R1_s"], 1),
                         "R3_s": round(m["R3_s"], 1), "moving_s": round(m["moving_s"], 1),
                         "scenic_rated_s": round(m["S_rated_s"], 1), "ride_rated_s": round(m["R_rated_s"], 1),
                         "cost": round(r[mode]["cost"], 2),
                         "same_as_shortest": r[mode]["segs"] == r[R.SHORTEST]["segs"]})
    return rows


# ---------------------------------------------------------------- 係数の感度
def coefficient_sweep(segments, ratings, pairs, settings: dict) -> list[dict]:
    """settings = {名前: params}。各設定・各モードについて次を集計する。

    - differs_from_shortest / differs_from_baseline：最短経路・基準設定と経路（区間の並び）が異なる組数
    - mean_*：全組（変化しなかった組も含む）の平均。所要時間 T、観光3・観光1・走行1・走行3 の走行秒数
    - median_extra_time_s / median_gain_s：最短と異なる組だけの中央値（遠回り、観光優先は観光3の増加・走行快適は走行1の減少）
    """
    solved = {name: solve_pairs(segments, ratings, pairs, p) for name, p in settings.items()}
    ref = solved[next(iter(settings))]
    rows = []
    for name, res in solved.items():
        for mode in (R.RIDE, R.TOUR):
            changed, dt, gain, n = 0, [], [], 0
            sums = Counter()
            for pk, r in res.items():
                if not r:
                    continue
                n += 1
                a, b = r[mode]["metrics"], r[R.SHORTEST]["metrics"]
                for k in ("time_s", "S3_s", "S1_s", "R1_s", "R3_s"):
                    sums[k] += a[k]
                sums["extra_time_s"] += a["time_s"] - b["time_s"]
                if r[mode]["segs"] != r[R.SHORTEST]["segs"]:
                    changed += 1
                    dt.append(a["time_s"] - b["time_s"])
                    gain.append(a["S3_s"] - b["S3_s"] if mode == R.TOUR else b["R1_s"] - a["R1_s"])
            vs_ref = sum(r[mode]["segs"] != ref[pk][mode]["segs"] for pk, r in res.items() if r)
            rows.append({"setting": name, "mode": mode, "pairs": n, "differs_from_shortest": changed,
                         "differs_from_baseline": vs_ref,
                         **{f"mean_{k}": round(v / n, 2) for k, v in sums.items()},
                         "median_extra_time_s": round(_median(dt), 1) if dt else 0.0,
                         "median_gain_s": round(_median(gain), 1) if gain else 0.0})
    return rows


def _median(xs):
    xs = sorted(xs)
    n = len(xs)
    return (xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2) if n else float("nan")


# ---------------------------------------------------------------- 通りごとの影響度
def corridor_influence(segments, corridors, neutral: dict, pairs, p, probes=((R.RIDE, "ride", (1, 3)), (R.TOUR, "scenic", (1, 3)))):
    """「その通りだけに点数を付けたら推薦経路が変わるか」を全組で調べ、変わる組の数を通りごとに数える。

    neutral：全通り未評価（暫定値）の区間評価。各組で、時間上限内の経路に乗りうる通り（prune で残る Arc の通り）
    だけを候補にし、その通りの走行点（走行快適）または観光点（観光優先）を 1 / 3 に振って再探索する。
    人手評価の結果を使わずに計算できるので、評価の前に「どこを評価すべきか」を決めるのに使える。
    """
    corridor_of = {sid: cid for cid, sids in corridors.items() for sid in sids}
    hits = defaultdict(set)
    reach = defaultdict(set)
    for pr in pairs:
        prob = R.RoutingProblem(segments, neutral, pr["o"], pr["g"])
        base = prob.shortest(p)
        if base is None:
            continue
        limit, cap = prob.limits(base, p)
        prob.prune(limit, p)
        ref = {m: prob.constrained(p, m, limit, cap, base) for m in (R.RIDE, R.TOUR)}
        cands = {corridor_of.get(prob.arcs[i].seg) for i in prob.viable} - {None}
        for cid in cands:
            reach[cid].add(pr["pair"])
            for mode, key, values in probes:
                if pr["pair"] in hits[cid]:
                    break
                for v in values:
                    prob.ratings = {**neutral, **{sid: {**neutral[sid], key: v, f"{key}_default": False}
                                                  for sid in corridors[cid] if sid in neutral}}
                    lim, cp = prob.limits(base, p)        # 点数は最短経路に影響しない（走行1の上限だけ変わりうる）
                    path = prob.constrained(p, mode, lim, cp, base)
                    prob.ratings = neutral
                    if path != ref[mode]:
                        hits[cid].add(pr["pair"])
                        break
    return {cid: {"pairs_changed": len(hits.get(cid, ())), "pairs_reachable": len(reach[cid])} for cid in reach}


# ---------------------------------------------------------------- 評価対象の選び方の比較
def random_truth(corridors: dict, segments: dict, seed: int, weights=(2, 6, 2)) -> dict:
    """シミュレーション上の参照評価：各通りの観光点・走行点を P(1,2,3) = (0.2, 0.6, 0.2) で独立に生成する（trunk の走行は 1）。"""
    rng = random.Random(seed)
    out = {}
    for cid, sids in corridors.items():
        trunk = any(segments[s]["highway"] == "trunk" for s in sids if s in segments)
        scenic = rng.choices((1, 2, 3), weights)[0]
        ride = 1 if trunk else rng.choices((1, 2, 3), weights)[0]
        out[cid] = (scenic, ride)
    return out


def agreement(solved_a: dict, solved_b: dict, modes=(R.RIDE, R.TOUR)) -> float:
    """2 つの計算結果で、推薦経路（区間の並び）が一致する (組, モード) の割合。"""
    n = same = 0
    for pk, a in solved_a.items():
        b = solved_b.get(pk)
        if not a or not b:
            continue
        for m in modes:
            n += 1
            same += a[m]["segs"] == b[m]["segs"]
    return same / n if n else float("nan")


def reference_problems(segments, ref_ratings, pairs, p) -> dict:
    """参照評価のもとでの各組の問題・時間上限・走行1上限（評価対象の選び方の実験で、経路を参照評価で採点するため）。"""
    out = {}
    for pr in pairs:
        prob = R.RoutingProblem(segments, ref_ratings, pr["o"], pr["g"])
        base = prob.shortest(p)
        if base is None:
            continue
        limit, cap = prob.limits(base, p)
        out[pr["pair"]] = (prob, limit, cap)
    return out


def score_under_reference(ref_probs: dict, solved: dict, p, modes=(R.RIDE, R.TOUR)) -> dict:
    """solved の経路を参照評価で採点する。{(組, モード): (費用 J, 実行可能か)}。

    有向区間の並び（Arc の番号）は評価に依存しないので、同じ組の問題にそのまま当てはめられる。
    """
    out = {}
    for pk, (prob, limit, cap) in ref_probs.items():
        r = solved.get(pk)
        if not r:
            continue
        for m in modes:
            path = list(r[m]["path"])
            feasible = prob.path_time(path, p) <= limit + 1e-6 and (m != R.TOUR or prob.rough_s(path, p) <= cap + 1e-6)
            out[pk, m] = (prob.path_cost(path, p, m), feasible)
    return out


def selection_curve(segments, corridors, neutral, truth: dict, order: list[str], budgets, pairs, p, full=None,
                    ref_probs=None) -> list[dict]:
    """order の先頭 k 本だけ参照評価の点を与え、残りを暫定値にして解いた推薦を、全通りに参照評価を与えた推薦と比べる。

    指標（(組, モード) = 119 組 × 走行快適・観光優先 が分母）
    - agreement：推薦経路（区間の並び）が一致する割合
    - cost_agreement：推薦経路を参照評価で採点したとき、制約を満たし、費用が全通り評価時の最適費用と一致する割合
      （費用が同じ別経路＝同点の最適解も一致とみなす）
    - mean_regret_s：参照評価での費用の超過（秒相当）の平均。制約を満たさない経路は除く
    - infeasible：参照評価の走行1上限を満たさなくなった件数（観光優先のみ起こりうる）
    """
    if full is None:
        full = solve_pairs(segments, RS.with_corridor_scores(neutral, corridors, truth), pairs, p)
    if ref_probs is None:
        ref_probs = reference_problems(segments, RS.with_corridor_scores(neutral, corridors, truth), pairs, p)
    best = score_under_reference(ref_probs, full, p)
    rows = []
    for k in budgets:
        partial = RS.with_corridor_scores(neutral, corridors, {c: truth[c] for c in order[:k] if c in truth})
        res = solve_pairs(segments, partial, pairs, p)
        sc = score_under_reference(ref_probs, res, p)
        regrets = [sc[key][0] - best[key][0] for key in sc if sc[key][1]]
        rows.append({"k": k, "agreement": agreement(res, full),
                     "cost_agreement": sum(sc[key][1] and sc[key][0] <= best[key][0] + 1e-6 for key in sc) / len(sc),
                     "mean_regret_s": sum(regrets) / len(regrets) if regrets else float("nan"),
                     "infeasible": sum(not v[1] for v in sc.values()), "n": len(sc)})
    return rows


def usage_counts(solved: dict, corridors: dict, modes=MODES) -> Counter:
    corridor_of = {sid: cid for cid, sids in corridors.items() for sid in sids}
    c = Counter()
    for r in solved.values():
        if r:
            for m in modes:
                for cid in {corridor_of.get(s) for s in r[m]["segs"]} - {None}:
                    c[cid] += 1
    return c
