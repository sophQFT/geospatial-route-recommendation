"""探索アルゴリズムの正しさの検証：時間上限内の経路を全列挙した結果と、アルゴリズムの解を突き合わせる。"""
from __future__ import annotations

import math

import routing as R


def enumerate_routes(prob: R.RoutingProblem, p: dict, limit: float, max_routes: int = 200_000, max_expansions: int = 3_000_000):
    """START から GOAL までの「同じ交差点を 2 度通らない」経路のうち、所要時間が limit 以下のものを深さ優先で全列挙する。

    方向変化の加算時間も含めた所要時間で枝を刈る。経路数が max_routes、展開数が max_expansions を超えたら
    None（列挙を打ち切った）を返す。
    """
    secs = [prob.time_s(a, p) for a in prob.arcs]
    routes, expansions = [], 0
    stack = [(i, (i,), secs[i], frozenset({"START", prob.arcs[i].v})) for i in prob.out_of["START"]
             if not prob.excluded(prob.arcs[i])]
    while stack:
        i, path, t, seen = stack.pop()
        expansions += 1
        if expansions > max_expansions:
            return None
        if t > limit + 1e-7:
            continue
        if prob.arcs[i].v == "GOAL":
            routes.append(list(path))
            if len(routes) > max_routes:
                return None
            continue
        for j in prob.out_of[prob.arcs[i].v]:
            a = prob.arcs[j]
            if prob.u_turn(i, j) or prob.excluded(a) or (a.v in seen and a.v != "GOAL"):
                continue
            if prob.viable is not None and j not in prob.viable:
                continue
            stack.append((j, path + (j,), t + prob.turn_s(i, j, p) + secs[j], seen | {a.v}))
    return routes


def check_pair(prob: R.RoutingProblem, p: dict, max_routes: int = 200_000, max_expansions: int = 3_000_000) -> dict | None:
    """1 組について、全列挙での最小値とアルゴリズムの解の費用を比べる。"""
    res = R.recommend(prob, p)
    limit, cap = res["_limit_s"], res["_cap_s"]
    prob.prune(limit, p)
    routes = enumerate_routes(prob, p, limit, max_routes, max_expansions)
    if routes is None:
        return None
    t0 = prob.path_time(res[R.SHORTEST]["path"], p)
    out = {"routes_enumerated": len(routes)}
    best_time = min(prob.path_time(r, p) for r in routes)
    out["shortest_ok"] = math.isclose(best_time, t0, abs_tol=1e-6)
    for mode in (R.RIDE, R.TOUR):
        feas = [r for r in routes if mode == R.RIDE or prob.rough_s(r, p) <= cap + 1e-7]
        brute = min(prob.path_cost(r, p, mode) for r in feas)
        algo = res[mode]["cost"]
        path = res[mode]["path"]
        out[f"{mode}_brute"] = brute
        out[f"{mode}_algo"] = algo
        out[f"{mode}_ok"] = math.isclose(brute, algo, abs_tol=1e-6)
        out[f"{mode}_feasible"] = (prob.path_time(path, p) <= limit + 1e-6
                                   and (mode == R.RIDE or prob.rough_s(path, p) <= cap + 1e-6))
    return out
