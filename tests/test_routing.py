"""小さな格子状の道路網で、探索の性質を確かめるテスト（外部データ不要）。"""
import itertools
import math
import random

import pytest

import routing as R
import validation as V
from network import TO_LL

STEP_M = 100.0
X0, Y0 = 20000.0, -110000.0     # 平面直角座標 VI 系の適当な位置（鳥羽付近）


def grid_segments(n=4, oneway=None):
    """n×n の交差点を 100m 間隔で結ぶ格子。oneway = {区間ID: "forward"|"backward"}。"""
    segs = {}

    def node(i, j):
        return f"N{i}{j}"

    def add(sid, a, b):
        (i1, j1), (i2, j2) = a, b
        p1 = TO_LL(X0 + i1 * STEP_M, Y0 + j1 * STEP_M)
        p2 = TO_LL(X0 + i2 * STEP_M, Y0 + j2 * STEP_M)
        segs[sid] = {"id": sid, "category": "road", "coords": [p1, p2], "from_node": node(*a), "to_node": node(*b),
                     "oneway": (oneway or {}).get(sid, "both"), "highway": "residential", "length_m": STEP_M,
                     "tags": {}, "name": "", "ref": "", "area": "test"}

    for i, j in itertools.product(range(n), range(n)):
        if i + 1 < n:
            add(f"H{i}{j}", (i, j), (i + 1, j))
        if j + 1 < n:
            add(f"V{i}{j}", (i, j), (i, j + 1))
    return segs


def problem(segs, ratings, o=("H00", 50.0), g=("H23", 50.0)):
    return R.RoutingProblem(segs, ratings, (o[0], o[1], 0.0), (g[0], g[1], 0.0))


def test_shortest_time_matches_enumeration():
    segs = grid_segments()
    prob = problem(segs, {})
    p = R.params_with()
    path = prob.shortest(p)
    routes = V.enumerate_routes(prob, p, limit=10_000)
    assert math.isclose(prob.path_time(path, p), min(prob.path_time(r, p) for r in routes))


@pytest.mark.parametrize("seed", range(8))
def test_constrained_modes_match_brute_force(seed):
    """ランダムな評価を付けた格子で、走行快適・観光優先の費用が全列挙の最小値と一致し、制約を満たす。"""
    rng = random.Random(seed)
    segs = grid_segments()
    ratings = {sid: {"scenic": rng.choice([1, 2, 2, 3]), "ride": rng.choice([1, 2, 2, 3])} for sid in segs}
    prob = problem(segs, ratings)
    out = V.check_pair(prob, R.params_with(gamma=0.5))
    assert out is not None and out["routes_enumerated"] > 1
    for mode in ("ride", "tour"):
        assert out[f"{mode}_feasible"]
        assert out[f"{mode}_ok"], (mode, out)
    assert out["shortest_ok"]


def test_scenic_road_attracts_tour_route_within_limit():
    segs = grid_segments()
    base = problem(segs, {})
    p = R.params_with(gamma=0.5)
    short = base.shortest(p)
    # 最短経路に含まれない迂回路の区間を観光 3 にする
    used = set(base.segment_ids(short))
    scenic = {sid: {"scenic": 3} for sid in segs if sid not in used}
    prob = problem(segs, scenic)
    res = R.recommend(prob, p)
    assert res["tour"]["metrics"]["S3_s"] > 0
    assert res["tour"]["metrics"]["time_s"] <= res["_limit_s"] + 1e-6
    assert res["shortest"]["path"] == short or prob.path_time(res["shortest"]["path"], p) == pytest.approx(prob.path_time(short, p))


def test_excluded_segment_is_never_used():
    segs = grid_segments()
    p = R.params_with()
    first = problem(segs, {}).shortest(p)
    blocked = problem(segs, {}).segment_ids(first)[1]
    prob = problem(segs, {blocked: {"exclude": True}})
    res = R.recommend(prob, p)
    for mode in ("shortest", "ride", "tour"):
        assert blocked not in prob.segment_ids(res[mode]["path"])


def test_oneway_is_respected():
    segs = grid_segments(oneway={"H10": "backward"})   # N10 → N20 は通れない
    prob = problem(segs, {}, o=("H00", 50.0), g=("H20", 50.0))
    path = prob.shortest(R.params_with())
    for i in path:
        a = prob.arcs[i]
        if a.seg == "H10":
            assert a.u == "N20" and a.v == "N10"


def test_turn_delay_counted():
    segs = grid_segments()
    prob = problem(segs, {}, o=("H00", 50.0), g=("V22", 50.0))
    p = R.params_with()
    path = prob.shortest(p)
    m = prob.measure(path, p)
    assert m["time_s"] == pytest.approx(m["moving_s"] + p["turn_delay_s"] * m["turns"])
    assert m["turns"] >= 1


def test_tour_respects_rough_allowance():
    segs = grid_segments()
    rng = random.Random(3)
    ratings = {sid: {"scenic": 3 if rng.random() < .4 else 2, "ride": 1 if rng.random() < .5 else 2} for sid in segs}
    prob = problem(segs, ratings)
    p = R.params_with(gamma=0.6)
    res = R.recommend(prob, p)
    assert prob.rough_s(res["tour"]["path"], p) <= res["_cap_s"] + 1e-6


def test_via_route_passes_marked_segment():
    segs = grid_segments()
    p = R.params_with()
    prob = problem(segs, {})
    short = set(prob.segment_ids(prob.shortest(p)))
    target = next(s for s in ("V11", "V12", "H11", "H12") if s not in short)
    res = R.recommend(prob, p, via_points={target: 50.0})
    if res["_via_used"]:
        assert target in prob.segment_ids(res["tour_via"]["path"])
        assert res["tour_via"]["metrics"]["time_s"] <= res["_limit_s"] + 1e-6
