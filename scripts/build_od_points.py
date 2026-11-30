"""出発地（交通拠点）と目的地（観光地点）の表 `data/reference/od_points.csv` を作る。

- 交通拠点：OSM の鉄道駅・旅客船ターミナル、および OSM の定期船航路（route=ferry）の島側の端点
- 観光地点：OSM の観光施設・寺社・公園など（名前のあるもの）から選んだ地点と、
  観光協会等の公開ページで所在地を確認した地点（座標は公開地図上の代表点）
入力：data/raw/osm_pois.json、data/raw/osm_ferry_routes.json（`data_loader.fetch_osm_pois()` ほかで取得）
"""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import network as N  # noqa: E402

# OSM 要素 → (点ID, 表示名, 種別)。種別 hub=交通拠点、spot=観光地点
OSM_PICK = {
    "n8172707409": ("H01", "鳥羽駅", "hub"),
    "n8172239898": ("H02", "中之郷駅", "hub"),
    "n8172244632": ("H03", "志摩赤崎駅", "hub"),
    "n8172244631": ("H04", "船津駅", "hub"),
    "w183719455": ("H05", "鳥羽マリンターミナル", "hub"),
    "w464480779": ("H06", "中之郷桟橋（市営定期船）", "hub"),
    "w183967154": ("S01", "鳥羽水族館", "spot"),
    "w183562514": ("S02", "ミキモト真珠島（真珠博物館）", "spot"),
    "n1944360872": ("S03", "鳥羽みなとまち文学館", "spot"),
    "n1939769310": ("S04", "門野幾之進記念館", "spot"),
    "n4595793079": ("S05", "賀多神社", "spot"),
    "w1116420000": ("S06", "大山祇神社", "spot"),
    "n6447116113": ("S07", "鳥羽湾めぐり・イルカ島 のりば", "spot"),
    "w479211995": ("S08", "市民の森公園", "spot"),
    "w362218316": ("S09", "鳥羽中央公園", "spot"),
    "w714311909": ("S10", "伊射波神社", "spot"),
    "n7659977156": ("S11", "満留山神社", "spot"),
    "n12631683418": ("S12", "白瀧大明神", "spot"),
    "n2612117906": ("S13", "白言寺", "spot"),
    "w459672748": ("S14", "佐田浜東公園", "spot"),
    "n8206057336": ("S31", "八幡神社（答志）", "spot"),
    "n8206026237": ("S32", "本誓寺（答志）", "spot"),
}
# 定期船航路（OSM way）の島側の端点
FERRY_ENDS = {
    1034962090: [("H11", "答志港", 0), ("H12", "和具港", -1)],
    1034962098: [("H13", "桃取港", 0)],
}
# 公開ページで所在地を確認した地点（緯度, 経度, 参照元）
MANUAL = [
    ("S15", "小浜漁港・三ツ島の眺望", 34.499869, 136.834408, "https://www.iseshima-kanko.jp/spot/1581"),
    ("S16", "加楽音気神社", 34.491109, 136.834955, "https://www.kankomie.or.jp/spot/22240"),
    ("S17", "日和山", 34.484777, 136.840387, "https://www.iseshima-kanko.jp/spot/1631"),
    ("S18", "鳥羽城跡・城山公園", 34.482452, 136.843772, "https://www.kankomie.or.jp/spot/23730"),
    ("S19", "鳥羽大庄屋かどや", 34.476247, 136.844520, "https://www.kankomie.or.jp/spot/22108"),
    ("S20", "金胎寺", 34.478956, 136.843740, "https://www.kankomie.or.jp/spot/22244"),
    ("S21", "赤崎神社", 34.471523, 136.845709, "https://www.kankomie.or.jp/spot/2948"),
    ("S22", "安楽島海水浴場", 34.465152, 136.871645, "https://www.kankomie.or.jp/spot/3475"),
    ("S33", "ブルーフィールド", 34.536316, 136.900497, "https://www.iseshima-kanko.jp/spot/121122"),
    ("S34", "和具サンシャインビーチ", 34.523210, 136.894882, "https://www.iseshima-kanko.jp/spot/1566"),
    ("S35", "九鬼嘉隆の胴塚", 34.520921, 136.902113, "https://www.iseshima-kanko.jp/spot/1646"),
    ("S36", "美多羅志神社", 34.527172, 136.899001, "https://www.iseshima-kanko.jp/spot/1538"),
    ("S37", "天望山レイフィールド", 34.517977, 136.884228, "https://www.iseshima-kanko.jp/spot/1776"),
]


def main():
    pois = json.loads((ROOT / "data/raw/osm_pois.json").read_text(encoding="utf-8"))["elements"]
    ferries = json.loads((ROOT / "data/raw/osm_ferry_routes.json").read_text(encoding="utf-8"))["elements"]
    rows = []
    for e in pois:
        key = e["type"][0] + str(e["id"])
        if key in OSM_PICK:
            pid, name, kind = OSM_PICK[key]
            c = e.get("center", e)
            rows.append((pid, name, kind, c["lon"], c["lat"], f"OSM {e['type']}/{e['id']}"))
    for e in ferries:
        for pid, name, idx in FERRY_ENDS.get(e["id"], []):
            g = e["geometry"][idx]
            rows.append((pid, name, "hub", g["lon"], g["lat"], f"OSM way/{e['id']}（定期船航路の端点）"))
    for pid, name, lat, lon, src in MANUAL:
        rows.append((pid, name, "spot", lon, lat, src))
    missing = {v[0] for v in OSM_PICK.values()} - {r[0] for r in rows}
    assert not missing, missing
    rows.sort()
    out = ROOT / "data/reference/od_points.csv"
    with out.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["point_id", "name", "kind", "lon", "lat", "area", "source"])
        for pid, name, kind, lon, lat, src in rows:
            w.writerow([pid, name, kind, f"{lon:.6f}", f"{lat:.6f}", N.area_of(lon, lat) or "", src])
    print(len(rows), "points →", out)


if __name__ == "__main__":
    main()
