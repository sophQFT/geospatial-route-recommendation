"""オープンデータの取得と、リポジトリ内の参照データの読み込み。

取得したファイルは `data/raw/` に保存し（Git 管理外）、2 回目以降は再利用する。
"""
from __future__ import annotations

import csv
import json
import re
import time
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
REF = ROOT / "data" / "reference"
RESULTS = ROOT / "results"

OSM_ROADS = RAW / "osm_roads_2026-11-22.osm"            # 道路評価に使った OSM のスナップショット（同じ ID を再現する）
OSM_POIS = RAW / "osm_pois.json"
N13_ZIP = RAW / "N13-24_5136_GEOJSON.zip"
CENSUS_CSV = RAW / "census_mie_r3.csv"
REGISTRY = REF / "segment_id_registry.json"
CORRIDORS = REF / "corridors.csv"
CENSUS_SECTIONS = REF / "census_sections_toba.geojson"
RATINGS = REF / "road_ratings.csv"
OD_POINTS = REF / "od_points.csv"

USER_AGENT = "geospatial-route-recommendation (portfolio research script)"
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter"]
BBOX = (136.8280, 34.4500, 136.9180, 34.5450)   # 西, 南, 東, 北（network.AREAS を包む矩形）


def _get(url: str, params: dict | None = None, timeout: int = 120) -> bytes:
    import requests
    r = requests.get(url, params=params, timeout=timeout, headers={"User-Agent": USER_AGENT})
    r.raise_for_status()
    return r.content


def overpass(query: str) -> bytes:
    last = None
    for host in OVERPASS:
        try:
            return _get(host, {"data": query}, timeout=180)
        except Exception as err:   # 混雑時は次のインスタンスへ（利用規約に従い間隔を空ける）
            last = err
            time.sleep(30)
    raise RuntimeError(f"Overpass の取得に失敗: {last}")


def fetch_osm_roads(dest: Path = RAW / "osm_roads_latest.osm") -> Path:
    """道路（way[highway]）とその構成ノードを OSM XML で取得する。

    注意：最新の OSM から作ると形状が変わった区間には新しい TB-ID が振られ、評価が付かなくなる。
    分析の再現には評価時点のスナップショット `osm_roads_2026-11-22.osm` を使う。
    """
    if not dest.exists():
        w, s, e, n = BBOX
        q = f"[out:xml][timeout:120];(way[highway]({s},{w},{n},{e}););(._;>;);out body;"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(overpass(q))
    return dest


def fetch_osm_pois(dest: Path = OSM_POIS) -> Path:
    """駅・旅客船ターミナル・観光施設・寺社・海水浴場など、名前のある地点を取得する。"""
    if not dest.exists():
        w, s, e, n = BBOX
        b = f"({s},{w},{n},{e})"
        q = (f"[out:json][timeout:120];("
             f"nwr[railway=station][name]{b};nwr[amenity=ferry_terminal][name]{b};"
             f"nwr[tourism~'^(attraction|museum|viewpoint|aquarium|gallery|theme_park)$'][name]{b};"
             f"nwr[historic][name]{b};nwr[amenity=place_of_worship][name]{b};"
             f"nwr[natural=beach][name]{b};nwr[leisure=park][name]{b};);out center tags;")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(overpass(q))
    return dest


def fetch_osm_coastline(dest: Path = RAW / "osm_coastline.json") -> Path:
    """海岸線（natural=coastline）を取得する。解説資料の地図で陸と海を塗り分けるのに使う。"""
    if not dest.exists():
        dest.write_bytes(overpass("[out:json][timeout:120];way[natural=coastline](34.40,136.77,34.60,136.98);out geom;"))
    return dest


def fetch_osm_ferry_routes(dest: Path = RAW / "osm_ferry_routes.json") -> Path:
    """定期船航路（答志島の港の位置に使う。scripts/build_od_points.py を参照）。"""
    if not dest.exists():
        dest.write_bytes(overpass("[out:json][timeout:60];way(1034962090);out tags geom;way(1034962092);out tags geom;"
                                  "way(1034962098);out tags geom;"))
    return dest


def fetch_n13(dest: Path = N13_ZIP) -> Path:
    """国土数値情報 道路（N13、2024 年度、メッシュ 5136）を取得する。"""
    if not dest.exists():
        page = "https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-N13-2024.html"
        html = _get(page).decode("utf-8")
        m = re.search(r"(?:\.\./)+data/N13/[^'\"\s]+5136_GEOJSON\.zip", html)
        if not m:
            raise RuntimeError("N13 のダウンロードリンクが見つかりません")
        dest.write_bytes(_get(urllib.parse.urljoin(page, m.group())))
    return dest


def fetch_census(dest: Path = CENSUS_CSV) -> Path:
    """道路交通センサス 令和3年度 一般交通量調査 箇所別基本表（三重県）を取得する。"""
    if not dest.exists():
        dest.write_bytes(_get("https://www.mlit.go.jp/road/census/r3/data/csv/kasyo24.csv"))
    return dest


def fetch_all() -> None:
    for f in (fetch_n13, fetch_census, fetch_osm_pois, fetch_osm_ferry_routes, fetch_osm_coastline):
        print(f.__name__, f())
    if not OSM_ROADS.exists():
        print("評価時点の道路スナップショットがないため最新の OSM を取得します（ID が一部変わります）")
        fetch_osm_roads()


# ---------------------------------------------------------------- 参照データ
def load_ratings(path: Path = RATINGS) -> dict[str, dict]:
    """通り（CR）単位の人手評価。空欄は未評価。"""
    out = {}
    for r in csv.DictReader(Path(path).read_text(encoding="utf-8").splitlines()):
        out[r["corridor_id"]] = {
            "ride": int(r["ride"]) if r["ride"] else None,
            "scenic": int(r["scenic"]) if r["scenic"] else None,
            "tag_scenery": r["tag_scenery"] == "1", "tag_townscape": r["tag_townscape"] == "1",
            "needs_discussion": r["needs_discussion"] == "1", "exclude": r["exclude"] == "1",
            "priority_via": r["priority_via"] == "1", "note": r["note"]}
    return out


def load_od_points(path: Path = OD_POINTS) -> dict[str, dict]:
    rows = csv.DictReader(Path(path).read_text(encoding="utf-8").splitlines())
    return {r["point_id"]: {**r, "lon": float(r["lon"]), "lat": float(r["lat"])} for r in rows}


def load_segments_cache(path: Path = RESULTS / "tables" / "segments.json") -> dict:
    return {s["id"]: s for s in json.loads(Path(path).read_text(encoding="utf-8"))}
