"""通りの評価 → 区間の評価の展開規則。"""
import road_scoring as RS


def make_segments():
    base = {"category": "road", "coords": [(136.84, 34.48), (136.841, 34.48)], "length_m": 90.0, "tags": {}}
    return {
        "TB-1": {**base, "highway": "trunk"},
        "TB-2": {**base, "highway": "residential"},
        "TB-3": {**base, "highway": "residential", "tags": {"bridge": "yes"}},
        "TB-4": {**base, "category": "footway", "highway": "footway"},
    }


def test_defaults_and_corridor_scores():
    segs = make_segments()
    corridors = {"CR-1": ["TB-1"], "CR-2": ["TB-2", "TB-3"]}
    ratings = {"CR-2": {"scenic": 3, "ride": None, "exclude": False, "priority_via": True}}
    out = RS.segment_ratings(segs, corridors, ratings)
    assert "TB-4" not in out                                    # 歩道は探索に使わない
    assert out["TB-1"]["ride"] == 1 and out["TB-1"]["ride_default"]   # 未評価の国道は走行 1（暫定）
    assert out["TB-2"]["scenic"] == 3 and not out["TB-2"]["scenic_default"]
    assert out["TB-2"]["ride"] == 2 and out["TB-2"]["ride_default"]
    neutral = RS.segment_ratings(segs, corridors, ratings, use_scores=False)
    assert neutral["TB-2"]["scenic"] == 2 and neutral["TB-2"]["scenic_default"]


def test_via_point_prefers_bridge():
    segs = make_segments()
    corridors = {"CR-2": ["TB-2", "TB-3"]}
    ratings = {"CR-2": {"priority_via": True}}
    assert list(RS.via_points(segs, corridors, ratings)) == ["TB-3"]


def test_with_corridor_scores_overrides_only_given():
    segs = make_segments()
    corridors = {"CR-1": ["TB-1"], "CR-2": ["TB-2", "TB-3"]}
    base = RS.segment_ratings(segs, corridors, {})
    out = RS.with_corridor_scores(base, corridors, {"CR-2": (1, 3)})
    assert out["TB-2"]["scenic"] == 1 and out["TB-3"]["ride"] == 3
    assert out["TB-1"] == base["TB-1"]
