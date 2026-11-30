"""通り（CR）単位の人手評価を、探索で使う区間（TB）単位の評価に展開する。

規則
- 通りの点数を、その通りに属するすべての区間に付ける
- 未評価：走行は国道（highway=trunk）なら暫定 1、それ以外は暫定 2。観光は暫定 2
  （暫定値は `*_default=True` で区別し、「人手で評価した区間の割合」の集計から除く）
- 推薦除外：経路に使わない。優先経由：観光優先の「優先経由 ON」で通過を目指す基準区間
"""
from __future__ import annotations

from collections import Counter

from network import metric_lines


def segment_ratings(segments: dict, corridors: dict, corridor_ratings: dict, use_scores: bool = True) -> dict:
    """{区間ID: {"scenic", "ride", "exclude", "via", "corridor", "scenic_default", "ride_default"}}。

    use_scores=False のときは点数を使わず暫定値だけにする（「評価なし」の比較用）。除外は残す。
    """
    out = {}
    corridor_of = {sid: cid for cid, sids in corridors.items() for sid in sids}
    for sid, s in segments.items():
        if s["category"] != "road":
            continue
        cid = corridor_of.get(sid)
        r = corridor_ratings.get(cid, {}) if cid else {}
        scenic = r.get("scenic") if use_scores else None
        ride = r.get("ride") if use_scores else None
        item = {"corridor": cid,
                "scenic": scenic or 2, "scenic_default": scenic is None,
                "ride": ride or (1 if s["highway"] == "trunk" else 2), "ride_default": ride is None,
                "exclude": bool(r.get("exclude")), "via": bool(r.get("priority_via"))}
        out[sid] = item
    return out


def with_corridor_scores(base: dict, corridors: dict, scores: dict) -> dict:
    """base（区間単位）の一部の通りだけ点数を差し替えたコピー。scores = {CR: (scenic, ride)}。"""
    out = dict(base)
    for cid, (scenic, ride) in scores.items():
        for sid in corridors.get(cid, []):
            if sid in out:
                out[sid] = {**out[sid], "scenic": scenic, "ride": ride, "scenic_default": False, "ride_default": False}
    return out


def via_points(segments: dict, corridors: dict, corridor_ratings: dict) -> dict:
    """優先経由の通りごとに基準点を 1 つ決める：橋の区間があればその最長区間、なければ通りの最長区間の中点。

    戻り値 {区間ID: 区間起点からの距離 m}。
    """
    lines = metric_lines(segments)
    out = {}
    for cid, r in corridor_ratings.items():
        if not r.get("priority_via") or cid not in corridors:
            continue
        members = [s for s in corridors[cid] if s in segments]
        bridges = [s for s in members if segments[s]["tags"].get("bridge") not in (None, "no", "")]
        sid = max(bridges or members, key=lambda s: lines[s].length)
        out[sid] = lines[sid].length / 2
    return out


def rating_summary(segments: dict, corridors: dict, corridor_ratings: dict) -> dict:
    rated = {c: r for c, r in corridor_ratings.items() if r.get("scenic") or r.get("ride")}
    length = {c: sum(segments[s]["length_m"] for s in corridors.get(c, []) if s in segments) for c in corridor_ratings}
    return {"corridors_total": len(corridors), "corridors_rated": len(rated),
            "rated_length_km": round(sum(length[c] for c in rated) / 1000, 1),
            "scenic": dict(sorted(Counter(r["scenic"] for r in rated.values() if r.get("scenic")).items())),
            "ride": dict(sorted(Counter(r["ride"] for r in rated.values() if r.get("ride")).items())),
            "exclude": sum(r["exclude"] for r in corridor_ratings.values()),
            "priority_via": sum(r["priority_via"] for r in corridor_ratings.values()),
            "needs_discussion": sum(r["needs_discussion"] for r in corridor_ratings.values())}
