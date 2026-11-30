"""OpenStreetMap の道路から「道路区間（TB）」を作り、国土数値情報・道路交通センサスを結合し、
通り（CR）にまとめる。

- 区間（segment）：交差点・属性の変化点・信号などで OSM の way を切った単位。経路探索の最小単位。
- 通り（corridor）：同じ種類・同じ名前でほぼまっすぐ続く区間をまとめた単位。人が評価する単位。

ID は `data/reference/segment_id_registry.json`（区間の形状ハッシュ → TB-ID）と
`data/reference/corridors.csv`（CR-ID → TB-ID の並び）で固定し、OSM を取り直しても評価が付け替わらないようにする。
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from pyproj import Transformer
from shapely.geometry import LineString, Point, box, shape
import numpy as np
import shapely
from shapely.ops import substring, unary_union

# 緯度経度 ⇄ 平面直角座標系 VI 系（EPSG:6675、単位 m）。三重県を含む系
TO_M = Transformer.from_crs(4326, 6675, always_xy=True).transform
TO_LL = Transformer.from_crs(6675, 4326, always_xy=True).transform

# 対象範囲（経度・緯度の矩形）。道路評価を行った範囲をそのまま引き継いでいる
AREAS = {
    "mainland": (136.8280, 34.4500, 136.8750, 34.5020),   # 鳥羽駅周辺の市街地〜安楽島地区
    "toshijima": (136.8350, 34.5050, 136.9180, 34.5450),  # 答志島
}

# 区間を切る判定に使う OSM タグ（このどれかが変わる点で区間を分ける）
SPLIT_TAGS = ['highway', 'name', 'ref', 'oneway', 'oneway:bicycle', 'motor_vehicle', 'motorcar', 'moped', 'access',
              'bicycle', 'foot', 'maxspeed', 'maxspeed:forward', 'maxspeed:backward', 'width', 'lanes', 'surface',
              'bridge', 'tunnel', 'layer', 'incline', 'sidewalk', 'shoulder', 'service', 'junction']
FOOT_TYPES = {'footway', 'path', 'pedestrian', 'cycleway', 'steps', 'bridleway', 'track'}
MAJOR_TYPES = {'trunk', 'primary', 'secondary', 'tertiary', 'trunk_link', 'primary_link', 'secondary_link', 'tertiary_link'}
N13_WIDTH = {'1': '<3m', '2': '3-5.5m', '3': '5.5-13m', '4': '13-19.5m', '5': '>=19.5m', '6': 'unknown'}


def to_metric(geom):
    """shapely のジオメトリを緯度経度から平面直角座標（m）へ変換する。"""
    return shapely.transform(geom, lambda xy: np.column_stack(TO_M(xy[:, 0], xy[:, 1])))


def area_polygon(areas: dict = AREAS):
    return unary_union([box(*b) for b in areas.values()])


def area_of(lon: float, lat: float, areas: dict = AREAS) -> str | None:
    for name, (w, s, e, n) in areas.items():
        if w <= lon <= e and s <= lat <= n:
            return name
    return None


# ---------------------------------------------------------------- 1. OSM → 道路区間
def _tags(e) -> dict:
    return {t.get('k'): t.get('v') for t in e.findall('tag')}


def build_segments(osm_path: Path, registry_path: Path, areas: dict = AREAS, update_registry: bool = False) -> list[dict]:
    """OSM XML（Overpass の `way[highway]` を `out body geom` で取ったもの等）から道路区間を作る。

    1. way を隣り合うノード間の辺に分解する
    2. 「分岐する点・属性が変わる点・信号/一時停止/障害物」を区切りにして辺をつなぎ直す（曲線の途中の頂点では切らない）
    3. 対象範囲で切り取り、平面直角座標で長さを測る
    4. 形状のハッシュでレジストリを引き、TB-ID を付ける（新しい形状だけに続き番号を振る）
    """
    area = area_polygon(areas)
    root = ET.parse(osm_path).getroot()
    nodes = {int(n.get('id')): n for n in root.findall('node')}
    xy = {n: (float(e.get('lon')), float(e.get('lat'))) for n, e in nodes.items()}
    edges, adj = [], defaultdict(list)
    for w in root.findall('way'):
        t = _tags(w)
        if 'highway' not in t or t.get('area') == 'yes':
            continue
        ns = [int(n.get('ref')) for n in w.findall('nd')]
        if not all(n in xy for n in ns):
            continue
        sig = tuple(t.get(k, '') for k in SPLIT_TAGS)
        for u, v in zip(ns, ns[1:]):
            if u == v or xy[u] == xy[v]:
                continue
            idx = len(edges)
            edges.append({'u': u, 'v': v, 'tags': t, 'way': int(w.get('id')), 'sig': sig})
            adj[u].append(idx)
            adj[v].append(idx)

    stops = set()
    for n, es in adj.items():
        nt = _tags(nodes[n])
        if (len(es) != 2 or edges[es[0]]['sig'] != edges[es[1]]['sig'] or nt.get('barrier')
                or nt.get('highway') in ('traffic_signals', 'stop')):
            stops.add(n)
    used, chains = set(), []

    def walk(start, edge_id):
        ns, ids, current = [start], [], start
        while edge_id not in used:
            used.add(edge_id)
            e = edges[edge_id]
            ids.append(edge_id)
            current = e['v'] if e['u'] == current else e['u']
            ns.append(current)
            if current in stops:
                break
            opts = [i for i in adj[current] if i not in used]
            if not opts:
                break
            edge_id = opts[0]
        chains.append((ns, ids))

    for n in sorted(stops):
        for i in adj[n]:
            if i not in used:
                walk(n, i)
    for i, e in enumerate(edges):
        if i not in used:
            walk(e['u'], i)

    segments = []
    for ns, es in chains:
        clipped = LineString([xy[n] for n in ns]).intersection(area)
        geoms = [clipped] if clipped.geom_type == 'LineString' else list(getattr(clipped, 'geoms', []))
        for geom in geoms:
            if geom.geom_type != 'LineString' or geom.is_empty:
                continue
            metric = to_metric(geom)
            if metric.length < 0.5:
                continue
            coords = list(geom.coords)
            t = edges[es[0]]['tags']
            way_ids = sorted({edges[i]['way'] for i in es})
            reverse = coords[0] > coords[-1]           # 向きを決定的にそろえる（OSM の向きは oneway 側で保持）
            if reverse:
                coords.reverse()
                metric = LineString(list(metric.coords)[::-1])
            osm_forward = (ns[0] == edges[es[0]]['u']) != reverse
            ow = t.get('oneway', '')
            if not ow and t.get('junction') == 'roundabout':
                ow = 'yes'
            if ow in ('yes', '1', 'true'):
                oneway = 'forward' if osm_forward else 'backward'
            elif ow == '-1':
                oneway = 'backward' if osm_forward else 'forward'
            else:
                oneway = 'both' if ow == 'no' else 'unspecified'
            mid = metric.interpolate(.5, normalized=True)
            lon, lat = TO_LL(mid.x, mid.y)
            h = t['highway']
            category = 'road'
            if h in FOOT_TYPES:
                category = 'footway'
            if t.get('access') in ('private', 'no') or t.get('motor_vehicle') == 'no' or h in ('construction', 'proposed'):
                category = 'restricted'
            node_ids = []
            for c in (coords[0], coords[-1]):
                nearest = min(ns, key=lambda n: (xy[n][0] - c[0]) ** 2 + (xy[n][1] - c[1]) ** 2)
                node_ids.append('OSM-' + str(nearest) if math.dist(xy[nearest], c) < 1e-8
                                else '境界-' + hashlib.sha1(str(c).encode()).hexdigest()[:8])
            key = '|'.join([','.join(map(str, way_ids)), *node_ids, json.dumps(coords, ensure_ascii=False)])
            segments.append({'key': hashlib.sha1(key.encode()).hexdigest(), 'coords': coords, 'tags': t,
                             'ways': way_ids, 'from_node': node_ids[0], 'to_node': node_ids[1], 'lat': lat, 'lon': lon,
                             'length_m': round(metric.length, 1), 'category': category, 'oneway': oneway,
                             'highway': h, 'name': t.get('name', ''), 'ref': t.get('ref', ''),
                             'area': area_of(lon, lat, areas)})

    registry = json.loads(Path(registry_path).read_text(encoding='utf-8')) if Path(registry_path).exists() else {}
    next_id = max([int(v.split('-')[-1]) for v in registry.values()] + [0]) + 1
    for s in sorted(segments, key=lambda s: (s['category'] != 'road', -s['lat'], s['lon'], s['key'])):
        if s['key'] not in registry:
            registry[s['key']] = f'TB-{next_id:03d}'
            next_id += 1
        s['id'] = registry[s['key']]
    if update_registry:
        Path(registry_path).write_text(json.dumps(registry, indent=2), encoding='utf-8')
    segments.sort(key=lambda s: s['id'])
    assert len({s['id'] for s in segments}) == len(segments)
    return segments


# ---------------------------------------------------------------- 2. 国土数値情報 N13（道路）の幅員区分
def attach_n13_width(segments: list[dict], n13_zip: Path, areas: dict = AREAS, tol_m: float = 12.0, margin_m: float = 2.0) -> None:
    """区間の 15%・50%・85% の 3 点から最寄りの N13 道路を探し、3 点とも同じ幅員区分なら採用する。

    近くに別の幅員区分の道路が（最寄り＋margin_m 以内に）あるときは対応が不確かなので付けない。
    tol_m の既定 12 m は、N13 の地図情報レベル（縮尺 1/25,000 相当）での位置のずれを見込んだ値。
    """
    area = area_polygon(areas)
    w, s, e, n = area.bounds
    with zipfile.ZipFile(n13_zip) as z:
        data = json.loads(z.read(next(x for x in z.namelist() if x.endswith('.geojson'))))
    near = []
    for f in data['features']:
        c = f['geometry']['coordinates']
        if not any(w - .003 <= p[0] <= e + .003 and s - .003 <= p[1] <= n + .003 for p in c):
            continue
        g = shape(f['geometry'])
        if g.intersects(area.buffer(.002)):
            near.append((to_metric(g), f['properties']))
    for seg in segments:
        seg['n13_width'] = None
        if seg['category'] != 'road':
            continue
        line = LineString([TO_M(*c) for c in seg['coords']])
        picked = []
        for pt in (line.interpolate(v, normalized=True) for v in (.15, .5, .85)):
            dist = sorted((g.distance(pt), i) for i, (g, _) in enumerate(near))
            if not dist or dist[0][0] > tol_m:
                continue
            code = near[dist[0][1]][1]['N13_006']
            if any(d < dist[0][0] + margin_m and near[i][1]['N13_006'] != code for d, i in dist[1:4]):
                continue
            picked.append(code)
        if len(picked) == 3 and len(set(picked)) == 1:
            seg['n13_width'] = N13_WIDTH.get(picked[0])


# ---------------------------------------------------------------- 3. 道路交通センサス（令和3年度）の交通量
def _number(v):
    try:
        return float(v) if '.' in str(v) else int(v)
    except (TypeError, ValueError):
        return None


def attach_census(segments: list[dict], census_csv: Path, section_geojson: Path, tol_m: float = 15.0) -> None:
    """センサスの箇所別基本表（CSV）を、区間番号で参照線（GeoJSON）に結合し、幹線道路の区間に重ねる。

    センサスの CSV には線形が含まれないため、区間番号ごとの参照線（`data/reference/census_sections_toba.geojson`）を介する。
    区間の 5 点がすべて参照線から 15m 以内にあり、2 番目に近い参照線と 3m 以上差がある場合だけ結合する。
    """
    rows = list(csv.DictReader(Path(census_csv).read_text(encoding='cp932').splitlines()))
    census = {r['交通調査基本区間番号']: r for r in rows}
    refs = []
    for f in json.loads(Path(section_geojson).read_text(encoding='utf-8'))['features']:
        section = str(f['properties'].get('交通調査基本区間番号'))
        if section in census:
            refs.append((to_metric(shape(f['geometry'])), census[section], section))
    for seg in segments:
        seg.update(traffic_24h=None, traffic_12h=None, large_vehicle_pct=None, census_speed_limit=None, census_carriageway_m=None,
                   census_route='', census_section='')
        if seg['highway'] not in MAJOR_TYPES:
            continue
        line = LineString([TO_M(*c) for c in seg['coords']])
        pts = [line.interpolate(v, normalized=True) for v in (.1, .3, .5, .7, .9)]
        cands = []
        for g, r, section in refs:
            ds = [g.distance(p) for p in pts]
            if max(ds) < tol_m:
                cands.append((sum(ds) / len(ds), r, section))
        cands.sort(key=lambda x: x[0])
        if not cands or (len(cands) > 1 and cands[1][0] - cands[0][0] < 3):
            continue
        _, r, section = cands[0]
        seg.update(traffic_24h=_number(r.get('２４時間自動車類交通量（上下合計）／合計（台）')),
                   traffic_12h=_number(r.get('昼間１２時間自動車類交通量（上下合計）／合計（台）')),
                   large_vehicle_pct=_number(r.get('昼間１２時間大型車混入率（％）')),
                   census_speed_limit=_number(r.get('指定最高速度（ｋｍ／ｈ）')),
                   census_carriageway_m=_number(r.get('幅員構成／車道幅員（ｍ）')), census_route=r.get('路線名', ''),
                   census_section=section)


# ---------------------------------------------------------------- 4. 通り（corridor）
def _away_bearing(seg: dict, node: str) -> float:
    c = [TO_M(*x) for x in seg['coords']]
    if seg['to_node'] == node:
        c = c[::-1]
    (x0, y0), (x1, y1) = c[0], c[1]
    return math.degrees(math.atan2(x1 - x0, y1 - y0))


def group_corridors(segments: dict, straight_deg: float = 150.0) -> list[list[str]]:
    """通りのまとめ方（初期案の生成規則）。

    交差点で「同じ道路種別・同じ名前の区間がほぼまっすぐ（なす角 150°以上）続く」とき、最もまっすぐな組から順に
    1 対 1 でつなぐ（Union-Find）。国道は路線番号（ref）ごとに 1 本の通りにする。
    実際の ID 表は、この規則で作った初期案に、評価の過程で行った分割（3 件）と範囲拡大時の追加を反映して固定している。
    """
    roads = {k: s for k, s in segments.items() if s['category'] == 'road'}
    parent = {k: k for k in roads}

    def find(k):
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    at_node = defaultdict(list)
    for k, s in roads.items():
        at_node[s['from_node']].append(k)
        at_node[s['to_node']].append(k)
    for node, ks in at_node.items():
        pairs = []
        for i, a in enumerate(ks):
            for b in ks[i + 1:]:
                sa, sb = roads[a], roads[b]
                if sa['highway'] != sb['highway'] or sa['name'] != sb['name'] or sa['highway'] == 'trunk':
                    continue
                diff = abs((_away_bearing(sa, node) - _away_bearing(sb, node) + 540) % 360 - 180)
                if diff >= straight_deg:
                    pairs.append((diff, a, b))
        used = set()
        for _, a, b in sorted(pairs, reverse=True):
            if a in used or b in used:
                continue
            used |= {a, b}
            parent[find(a)] = find(b)
    by_ref = defaultdict(list)
    for k, s in roads.items():
        if s['highway'] == 'trunk':
            by_ref[s['ref']].append(k)
    for ks in by_ref.values():
        for k in ks[1:]:
            parent[find(ks[0])] = find(k)
    groups = defaultdict(list)
    for k in roads:
        groups[find(k)].append(k)
    return [sorted(g) for g in groups.values()]


def load_corridors(path: Path, segments: dict) -> dict[str, list[str]]:
    """固定した通りの ID 表。範囲外になった区間は除く。"""
    out = {}
    for r in csv.DictReader(Path(path).read_text(encoding='utf-8-sig').splitlines()):
        kept = [sid for sid in r['道路ID'].split() if sid in segments]
        if kept:
            out[r['通りID']] = kept
    return out


# ---------------------------------------------------------------- 5. 探索用の有向グラフ
@dataclass
class Arc:
    """向きのある区間（出発・到着点で切った区間の一部のこともある）。u → v へ進む。"""
    u: str
    v: str
    seg: str
    coords: list
    length: float
    highway: str


_LINES: dict = {}


def metric_lines(segments: dict) -> dict:
    key = id(segments)
    if key not in _LINES:
        _LINES[key] = {k: LineString([TO_M(*c) for c in s['coords']]) for k, s in segments.items()}
    return _LINES[key]


def snap(segments: dict, lon: float, lat: float, avoid: set | None = None) -> tuple[str, float, float]:
    """地点を最寄りの車道区間上の点に合わせる。戻り値 (区間ID, 区間起点からの距離 m, 地点からのずれ m)。"""
    p = Point(TO_M(lon, lat))
    lines = {k: l for k, l in metric_lines(segments).items()
             if segments[k]['category'] == 'road' and k not in (avoid or set())}
    sid = min(lines, key=lambda k: lines[k].distance(p))
    line = lines[sid]
    pos = min(max(line.project(p), 0.5), line.length - 0.5)   # 端ちょうどだと分割片の長さが 0 になるため
    return sid, pos, line.distance(p)


def build_arcs(segments: dict, cuts: dict) -> list[Arc]:
    """車道の区間を向きのある Arc にする。一方通行は OSM の向きに従う。cuts で出発・到着点を区間の途中に挿入する。"""
    arcs = []
    lines = metric_lines(segments)
    for sid, s in segments.items():
        if s['category'] != 'road':
            continue
        line = lines[sid]
        marks = sorted([(0.0, s['from_node']), (line.length, s['to_node'])] + cuts.get(sid, []))
        for (a, u), (b, v) in zip(marks, marks[1:]):
            if b - a < 0.01:
                continue
            piece = [TO_LL(*c) for c in substring(line, a, b).coords]
            if s['oneway'] != 'backward':
                arcs.append(Arc(u, v, sid, piece, b - a, s['highway']))
            if s['oneway'] != 'forward':
                arcs.append(Arc(v, u, sid, piece[::-1], b - a, s['highway']))
    return arcs


def _bearing(a, b) -> float:
    ax, ay = TO_M(*a)
    bx, by = TO_M(*b)
    return math.degrees(math.atan2(bx - ax, by - ay))


def turn_angle(a: Arc, b: Arc) -> float:
    """a から b へ移るときの方向変化（0° = 直進）。"""
    return abs((_bearing(b.coords[0], b.coords[1]) - _bearing(a.coords[-2], a.coords[-1]) + 540) % 360 - 180)


def summarize(segments: dict) -> dict:
    vals = list(segments.values())
    return {'segments': len(vals), 'by_category': dict(Counter(s['category'] for s in vals)),
            'length_km': round(sum(s['length_m'] for s in vals) / 1000, 1),
            'n13_matched': sum(bool(s.get('n13_width')) for s in vals),
            'census_matched': sum(bool(s.get('census_section')) for s in vals)}
