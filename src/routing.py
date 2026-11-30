"""3 モードの片道経路推薦：最短時間・走行快適（ride）・観光優先（tour）。

記号（README・ノートブックと共通）
    t_e   区間 e の走行時間（秒）= 長さ / 速度
    T(P)  経路 P の推定所要時間 = Σ t_e + 5 秒 × 方向変化（45°超）の回数
    S_k   観光評価が k の区間の走行秒数の合計、R_k は走行評価が k の区間の合計
    J_tour(P) = T − γ S_3 + δ S_1      （既定 γ=0.30, δ=0.20）
    J_ride(P) = T + α R_1 − β R_3      （既定 α=1.00, β=0.10）
制約
    T(P) ≤ min(1.3 T_0, T_0 + 300)              T_0 は最短時間
    R_1(P) ≤ R_1(P_0) + min(30, 0.10 T_0)       観光優先のみ（走りにくい道を増やしすぎない）

探索の状態は「いま通っている有向区間（Arc）」。同じ交差点でも進入方向で次の方向変化が変わるため、
ノードではなく Arc を状態にする（line graph 上のダイクストラ法）。制約付きのモードは
(費用, 時間, 負担) のラベルを Arc ごとに複数保持し、全成分で劣るラベルを捨てる多重ラベル法で解く。
"""
from __future__ import annotations

import copy
import heapq
import math
from collections import defaultdict

from network import Arc, build_arcs, metric_lines, turn_angle

SHORTEST, RIDE, TOUR = "shortest", "ride", "tour"

DEFAULT_PARAMS = {
    "speed_kmh": 15.0,                 # 最高速度 20km/h の車両。信号・加減速を見込んだ仮定
    "turn_angle_deg": 45.0,            # これを超える方向変化を「曲がる」とする
    "turn_delay_s": 5.0,               # 曲がるときの減速による加算時間（全モード共通）
    "g_tour": {1: 0.20, 2: 0.0, 3: -0.30},   # 観光点 → 区間走行時間の倍率の増減（+δ / 0 / −γ）
    "g_ride": {1: 1.00, 2: 0.0, 3: -0.10},   # 走行点 → 倍率の増減（+α / 0 / −β）
    "min_multiplier": 0.5,
    "detour": {"ratio": 1.3, "plus_s": 300.0},
    "rough_allowance": {"seconds": 30.0, "ratio": 0.10},
}


def params_with(gamma=None, delta=None, alpha=None, beta=None, **changes) -> dict:
    """既定値をコピーして一部を変える。例：params_with(gamma=0.4)。"""
    p = copy.deepcopy(DEFAULT_PARAMS)
    if gamma is not None:
        p["g_tour"][3] = -gamma
    if delta is not None:
        p["g_tour"][1] = delta
    if alpha is not None:
        p["g_ride"][1] = alpha
    if beta is not None:
        p["g_ride"][3] = -beta
    for k, v in changes.items():
        p[k] = {**p[k], **v} if isinstance(v, dict) and isinstance(p.get(k), dict) else v
    return p


class RoutingProblem:
    """1 組の出発地・目的地に対する有向グラフと費用。

    ratings: {区間ID: {"scenic": 1-3, "ride": 1-3, "exclude": bool, "via": bool}}。無い項目は 2。
    origin / dest: network.snap() の戻り値 (区間ID, 区間起点からの距離 m, ずれ m)。
    """

    def __init__(self, segments: dict, ratings: dict, origin, dest):
        cuts = defaultdict(list)
        cuts[origin[0]].append((origin[1], "START"))
        cuts[dest[0]].append((dest[1], "GOAL"))
        self.segments, self.ratings = segments, ratings
        self.arcs: list[Arc] = build_arcs(segments, cuts)
        self.out_of = defaultdict(list)
        for i, a in enumerate(self.arcs):
            self.out_of[a.u].append(i)
        self._angle = {}
        self.viable = None          # prune() 後は「時間上限内の経路に乗りうる Arc」の集合

    def prune(self, limit: float, p: dict) -> int:
        """出発からの最短時間 + 区間 + 到着までの最短時間 > limit の Arc を探索から外す。

        方向変化の加算時間を無視した下界で判定するので、上限内の経路に乗る Arc を誤って外すことはない。
        """
        secs = [self.time_s(a, p) for a in self.arcs]

        def dijkstra(src, forward):
            adj = defaultdict(list)
            for i, a in enumerate(self.arcs):
                if self.excluded(a):
                    continue
                if forward:
                    adj[a.u].append((a.v, secs[i]))
                else:
                    adj[a.v].append((a.u, secs[i]))
            dist, q = {src: 0.0}, [(0.0, src)]
            while q:
                d, v = heapq.heappop(q)
                if d > dist[v]:
                    continue
                for w, x in adj[v]:
                    if d + x < dist.get(w, math.inf):
                        dist[w] = d + x
                        heapq.heappush(q, (d + x, w))
            return dist

        left, right = dijkstra("START", True), dijkstra("GOAL", False)
        self.viable = {i for i, a in enumerate(self.arcs)
                       if left.get(a.u, math.inf) + secs[i] + right.get(a.v, math.inf) <= limit + 1e-7}
        return len(self.viable)

    # ---- 区間の属性と費用
    def score(self, arc: Arc, key: str) -> int:
        return self.ratings.get(arc.seg, {}).get(key) or 2

    def excluded(self, arc: Arc) -> bool:
        return bool(self.ratings.get(arc.seg, {}).get("exclude"))

    def angle(self, i: int, j: int) -> float:
        if (i, j) not in self._angle:
            self._angle[i, j] = turn_angle(self.arcs[i], self.arcs[j])
        return self._angle[i, j]

    def time_s(self, arc: Arc, p: dict) -> float:
        return arc.length / (p["speed_kmh"] / 3.6)

    def multiplier(self, arc: Arc, p: dict, mode: str) -> float:
        """区間走行時間に掛ける倍率。除外区間は無限大。"""
        if self.excluded(arc):
            return math.inf
        if mode == SHORTEST:
            return 1.0
        g = p["g_tour"][self.score(arc, "scenic")] if mode == TOUR else p["g_ride"][self.score(arc, "ride")]
        return max(p["min_multiplier"], 1.0 + g)

    def turn_s(self, i: int, j: int, p: dict) -> float:
        return p["turn_delay_s"] if self.angle(i, j) > p["turn_angle_deg"] else 0.0

    def u_turn(self, i: int, j: int) -> bool:
        a, b = self.arcs[i], self.arcs[j]
        return a.seg == b.seg and b.v == a.u

    def path_time(self, path, p) -> float:
        return sum(self.time_s(self.arcs[i], p) for i in path) + sum(self.turn_s(a, b, p) for a, b in zip(path, path[1:]))

    def path_cost(self, path, p, mode) -> float:
        return (sum(self.time_s(self.arcs[i], p) * self.multiplier(self.arcs[i], p, mode) for i in path)
                + sum(self.turn_s(a, b, p) for a, b in zip(path, path[1:])))

    def rough_s(self, path, p) -> float:
        return sum(self.time_s(self.arcs[i], p) for i in path if self.score(self.arcs[i], "ride") == 1)

    # ---- 最短時間：line graph 上のダイクストラ法
    def shortest(self, p: dict):
        cost = [self.time_s(a, p) * self.multiplier(a, p, SHORTEST) for a in self.arcs]
        best, prev, queue = {}, {}, []
        for i in self.out_of["START"]:
            if math.isfinite(cost[i]):
                best[i] = cost[i]
                heapq.heappush(queue, (cost[i], i))
        while queue:
            c, i = heapq.heappop(queue)
            if c > best.get(i, math.inf):
                continue
            if self.arcs[i].v == "GOAL":
                path = [i]
                while path[-1] in prev:
                    path.append(prev[path[-1]])
                return path[::-1]
            for j in self.out_of[self.arcs[i].v]:
                if self.u_turn(i, j):
                    continue
                nc = c + self.turn_s(i, j, p) + cost[j]
                if nc < best.get(j, math.inf):
                    best[j], prev[j] = nc, i
                    heapq.heappush(queue, (nc, j))
        return None

    def limits(self, base_path, p) -> tuple[float, float]:
        """(所要時間の上限, 観光優先の走行1秒数の上限)。"""
        t0 = self.path_time(base_path, p)
        limit = min(t0 * p["detour"]["ratio"], t0 + p["detour"]["plus_s"])
        cap = self.rough_s(base_path, p) + min(p["rough_allowance"]["seconds"], p["rough_allowance"]["ratio"] * t0)
        return limit, cap

    # ---- 制約付き：多重ラベル法
    def constrained(self, p: dict, mode: str, limit: float, cap: float, incumbent) -> list[int]:
        """時間 ≤ limit（観光優先では走行1秒数 ≤ cap も）を満たし mode の費用を最小にする経路。

        incumbent（最短経路。常に実行可能）の費用を初期の上界にし、それ以上のラベルは作らない。
        """
        seconds = [self.time_s(a, p) for a in self.arcs]
        cost_of = [t * self.multiplier(a, p, mode) for t, a in zip(seconds, self.arcs)]
        rough = [t if (mode == TOUR and self.score(a, "ride") == 1) else 0.0 for t, a in zip(seconds, self.arcs)]
        if mode != TOUR:
            cap = math.inf
        best_path, best_cost = list(incumbent), self.path_cost(incumbent, p, mode)
        labels = defaultdict(list)
        queue = []

        def push(i, cost, time, burden, parent):
            if cost >= best_cost or time > limit + 1e-8 or burden > cap + 1e-8:
                return
            old = labels[i]
            if any(c <= cost and t <= time and r <= burden for c, t, r in old):
                return
            labels[i] = [(c, t, r) for c, t, r in old if not (cost <= c and time <= t and burden <= r)] + [(cost, time, burden)]
            heapq.heappush(queue, (cost, time, burden, i, parent))

        for i in self.out_of["START"]:
            push(i, cost_of[i], seconds[i], rough[i], ())
        while queue:
            cost, time, burden, i, parent = heapq.heappop(queue)
            if (cost, time, burden) not in labels[i]:
                continue
            path = parent + (i,)
            if self.arcs[i].v == "GOAL":
                return list(path)           # 費用の小さい順に取り出すので、最初に着いたものが最適
            for j in self.out_of[self.arcs[i].v]:
                if self.u_turn(i, j) or (self.viable is not None and j not in self.viable):
                    continue
                d = self.turn_s(i, j, p)
                push(j, cost + cost_of[j] + d, time + seconds[j] + d, burden + rough[j], path)
        return best_path

    # ---- 優先経由：指定した区間を 1 か所以上通る観光優先経路
    def via_route(self, p: dict, marked: set[int], limit: float, cap: float):
        """marked のいずれかの Arc を通る経路のうち、観光費用が最小のもの（時間・走行1の上限つき）。

        状態を (Arc, 経由済みか) に広げ、逆向きダイクストラで求めた「残りの時間・費用の下界」で枝刈りする（A* 型）。
        閉路を含む解が出たときだけ、訪問済みノード集合を状態に加えて解き直す。
        """
        seconds = [self.time_s(a, p) for a in self.arcs]
        costs = [t * self.multiplier(a, p, TOUR) for t, a in zip(seconds, self.arcs)]
        rough = [t if self.score(a, "ride") == 1 else 0.0 for t, a in zip(seconds, self.arcs)]

        def bounds(weights):
            rev = defaultdict(list)
            for i, a in enumerate(self.arcs):
                if self.excluded(a):
                    continue
                rev[a.v, True].append(((a.u, True), weights[i]))
                rev[a.v, i in marked].append(((a.u, False), weights[i]))
            goal = ("GOAL", True)
            dist, q = {goal: 0.0}, [(0.0, goal)]
            while q:
                d, v = heapq.heappop(q)
                if d != dist[v]:
                    continue
                for u, w in rev.get(v, ()):
                    if d + w < dist.get(u, math.inf):
                        dist[u] = d + w
                        heapq.heappush(q, (d + w, u))
            return dist

        bt = bounds(seconds)
        if bt.get(("START", False), math.inf) > limit:
            return None
        bc = bounds(costs)

        def solve(simple: bool):
            q, labels, serial = [], defaultdict(list), 0

            def offer(i, seen, t, r, c, prev, visited):
                nonlocal serial
                a = self.arcs[i]
                st = (a.v, seen)
                if self.excluded(a) or t + bt.get(st, math.inf) > limit + 1e-7 or r > cap + 1e-7:
                    return
                if a.v == "GOAL" and not seen:
                    return
                if simple and a.v in visited:
                    return
                visits = visited | {a.v} if simple else visited
                key, val = (i, seen), (c, t, r, visits)
                old = labels[key]
                if any(x <= c and y <= t and z <= r and v <= visits for x, y, z, v in old):
                    return
                labels[key] = [(x, y, z, v) for x, y, z, v in old if not (c <= x and t <= y and r <= z and visits <= v)] + [val]
                serial += 1
                heapq.heappush(q, (c + bc.get(st, math.inf), serial, i, seen, val, prev))

            for i in self.out_of["START"]:
                offer(i, i in marked, seconds[i], rough[i], costs[i], (), frozenset({"START"}))
            while q:
                _, _, i, seen, val, prev = heapq.heappop(q)
                if val not in labels[(i, seen)]:
                    continue
                path = prev + (i,)
                if self.arcs[i].v == "GOAL":
                    return list(path)
                c, t, r, visits = val
                for j in self.out_of[self.arcs[i].v]:
                    if self.u_turn(i, j):
                        continue
                    d = self.turn_s(i, j, p)
                    offer(j, seen or j in marked, t + seconds[j] + d, r + rough[j], c + costs[j] + d, path, visits)
            return None

        path = solve(False)
        if path and len({self.arcs[i].v for i in path}) != len(path):
            path = solve(True)
        return path

    # ---- 指標
    def measure(self, path, p) -> dict:
        arcs = [self.arcs[i] for i in path]
        secs = [self.time_s(a, p) for a in arcs]
        out = {"time_s": self.path_time(path, p), "length_m": sum(a.length for a in arcs),
               "turns": int(sum(self.angle(a, b) > p["turn_angle_deg"] for a, b in zip(path, path[1:])))}
        for key, name in (("scenic", "S"), ("ride", "R")):
            for k in (1, 3):
                out[f"{name}{k}_s"] = sum(t for t, a in zip(secs, arcs) if self.score(a, key) == k)
            out[f"{name}_rated_s"] = sum(t for t, a in zip(secs, arcs) if self.ratings.get(a.seg, {}).get(key) is not None
                                          and not self.ratings[a.seg].get(f"{key}_default"))
        out["moving_s"] = sum(secs)
        return out

    def segment_ids(self, path) -> list[str]:
        return list(dict.fromkeys(self.arcs[i].seg for i in path))

    def coords(self, path) -> list:
        return [c for i in path for c in self.arcs[i].coords]


def via_arcs(problem: RoutingProblem, via_points: dict) -> set[int]:
    """優先経由の基準点（区間ID → 区間起点からの距離 m）を含む Arc の番号。"""
    lines = metric_lines(problem.segments)
    from shapely.geometry import Point
    from network import TO_M
    marked = set()
    for i, a in enumerate(problem.arcs):
        if a.seg not in via_points:
            continue
        line = lines[a.seg]
        pos = via_points[a.seg]
        ends = sorted(line.project(Point(TO_M(*a.coords[k]))) for k in (0, -1))
        if ends[0] - .01 <= pos <= ends[1] + .01:
            marked.add(i)
    return marked


def recommend(problem: RoutingProblem, p: dict | None = None, via_points: dict | None = None) -> dict:
    """最短・走行快適・観光優先（＋優先経由 ON の観光優先）を返す。

    戻り値: {mode: {"path": [...], "metrics": {...}, "cost": float}, "_limit_s": ..., "_cap_s": ...}
    """
    p = p or DEFAULT_PARAMS
    base = problem.shortest(p)
    if base is None:
        raise ValueError("unreachable")
    limit, cap = problem.limits(base, p)
    out = {"_limit_s": limit, "_cap_s": cap}
    paths = {SHORTEST: base,
             RIDE: problem.constrained(p, RIDE, limit, cap, base),
             TOUR: problem.constrained(p, TOUR, limit, cap, base)}
    if via_points:
        marked = via_arcs(problem, via_points)
        tour = paths[TOUR]
        via = tour if any(i in marked for i in tour) else (problem.via_route(p, marked, limit, cap) if marked else None)
        paths["tour_via"] = via or tour
        out["_via_used"] = bool(via) and any(i in marked for i in paths["tour_via"])
    for mode, path in paths.items():
        cost_mode = TOUR if mode == "tour_via" else mode
        out[mode] = {"path": path, "metrics": problem.measure(path, p), "cost": problem.path_cost(path, p, cost_mode)}
    return out
