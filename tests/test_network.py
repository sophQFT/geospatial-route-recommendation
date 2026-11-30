"""実データでの道路網の再現性（data/raw/ に OSM のスナップショットがあるときだけ実行）。"""
import pytest

import data_loader as D
import network as N

pytestmark = pytest.mark.skipif(not D.OSM_ROADS.exists(), reason="data/raw/osm_roads_2026-11-22.osm がない")


@pytest.fixture(scope="module")
def segments():
    return {s["id"]: s for s in N.build_segments(D.OSM_ROADS, D.REGISTRY)}


def test_segment_ids_are_stable(segments):
    """評価時点のスナップショットからは、レジストリにない新しい ID が生まれない。"""
    import json
    registry_ids = set(json.loads(D.REGISTRY.read_text(encoding="utf-8")).values())
    assert set(segments) <= registry_ids
    assert sum(s["category"] == "road" for s in segments.values()) == 2368


def test_segments_inside_area_and_positive(segments):
    area = N.area_polygon().buffer(1e-8)
    from shapely.geometry import LineString
    assert all(s["length_m"] > 0 for s in segments.values())
    assert all(area.covers(LineString(s["coords"])) for s in segments.values())


def test_corridors_partition_roads(segments):
    corridors = N.load_corridors(D.CORRIDORS, segments)
    members = [sid for sids in corridors.values() for sid in sids]
    assert len(members) == len(set(members))                     # 1 区間は 1 つの通りだけに属する
    roads = {k for k, s in segments.items() if s["category"] == "road"}
    assert set(members) <= roads


def test_ratings_refer_to_known_corridors(segments):
    corridors = N.load_corridors(D.CORRIDORS, segments)
    ratings = D.load_ratings()
    assert set(ratings) <= set(corridors)
    assert all(r["scenic"] in (None, 1, 2, 3) and r["ride"] in (None, 1, 2, 3) for r in ratings.values())
