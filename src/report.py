"""解説資料（notebooks/route_recommendation.ipynb → docs/index.html）の図表を作る。

地図は「経路ごとの色・重複区間の線幅の段階表示・経路カード（地図＋比較表＋推薦理由）」の形式で描く。
背景は OpenStreetMap の海岸線から作った陸・海の面と道路網であり、外部の地図タイルは使わない。
"""
from __future__ import annotations

import base64
import json
from collections import Counter, defaultdict
from functools import lru_cache
from html import escape
from io import BytesIO

import matplotlib.pyplot as plt
import numpy as np
from matplotlib import font_manager
from shapely.geometry import LineString, Point, box
from shapely.ops import polygonize, substring, unary_union

import data_loader as D
import network as N

COLORS = {"shortest": "#0000ff", "ride": "#008000", "common": "#ff8000", "off": "#EF8000", "on": "#962A98",
          "g_base": "#EF8000", "g_alt": "#D62728", "g_common": "#777777"}
LAND, SEA, ROAD = "#f4f3ee", "#d6e6f2", "#cfcfcf"
CREDIT = "背景・道路形状：© OpenStreetMap contributors"

STYLE = """<style>
:root {color-scheme:light;}
body,.jp-Notebook,.jp-RenderedHTMLCommon {background:#fff!important;color:black!important;}
.jp-Notebook {max-width:1100px;margin:auto;padding:24px 32px!important;}
.jp-InputPrompt,.jp-OutputPrompt {display:none!important;}
.jp-Cell-outputWrapper,.jp-OutputArea,.jp-OutputArea-child,.jp-RenderedHTMLCommon {min-width:0;}
.jp-RenderedHTMLCommon {line-height:1.8;}
.jp-RenderedHTMLCommon h2 {margin-top:1.6em;} .jp-RenderedHTMLCommon h3 {margin-top:1.4em;}
.jp-RenderedHTMLCommon table {color:black;background:white;}
.jp-RenderedHTMLCommon svg {max-width:100%;height:auto;}
.route-card {display:grid;grid-template-columns:minmax(0,45fr) minmax(0,55fr);gap:24px;align-items:start;margin:8px 0 20px;width:100%;}
.route-map-column,.route-details {min-width:0;}
.route-map {display:block;width:100%;height:auto;}
.route-legend {display:flex;gap:7px 18px;flex-wrap:wrap;margin:8px 0;line-height:1.5;}
.route-legend span {display:inline-flex;align-items:center;gap:7px;white-space:nowrap;}
.legend-line {display:inline-block;width:29px;height:0;flex-shrink:0;}
.legend-diamond {display:inline-block;width:9px;height:9px;background:#962A98;transform:rotate(45deg);margin:0 10px;}
.route-caption,.route-credit {color:#555;line-height:1.6!important;margin:7px 0!important;}
.route-details h4 {margin:0 0 10px;font-weight:700;} .route-details h4:not(:first-child) {margin-top:20px;}
.route-details p {line-height:1.85;margin:10px 0;}
.route-table-scroll {overflow-x:auto;width:100%;}
table.route-table {border-collapse:collapse!important;width:100%;margin:0!important;table-layout:auto;}
table.route-table th,table.route-table td {padding:9px 6px!important;border:0!important;border-bottom:1px solid #d7dce0!important;text-align:right!important;vertical-align:middle!important;}
table.route-table thead th {background:#f0f3f5!important;font-weight:600;white-space:normal;}
table.route-table tbody th {text-align:left!important;font-weight:600;white-space:nowrap;}
table.route-table td {white-space:nowrap;} table.route-table tbody tr {background:#fff!important;}
table.route-table.wrap td {white-space:normal;text-align:left!important;}
.coverage-bars {max-width:640px;margin:8px 0 4px;}
.sensitivity-panel {max-width:740px;margin:12px 0 20px;}
.sensitivity-row {display:grid;grid-template-columns:10em 1fr 4.5em;gap:10px;align-items:center;margin:7px 0;}
.sensitivity-axis {display:flex;justify-content:space-between;margin-left:10.7em;margin-right:5.2em;color:#555;}
@media(max-width:1000px) {.route-card {grid-template-columns:1fr;gap:14px;} .route-map-column {width:100%;max-width:650px;margin:auto;}}
@media(max-width:600px) {.jp-Notebook {padding:12px 10px!important;} table.route-table th,table.route-table td {padding:7px 4px!important;}
 .sensitivity-row {grid-template-columns:9em 1fr 4em;gap:5px;} .sensitivity-axis {margin-left:9.4em;margin-right:4.4em;}}
@media print {.jp-Notebook {max-width:none;padding:0!important;} .route-card {break-inside:avoid;}}
</style>"""


def use_font():
    names = font_manager.get_font_names()
    plt.rcParams["font.family"] = [f for f in ("Yu Gothic", "Meiryo", "Noto Sans CJK JP", "IPAexGothic") if f in names] + ["sans-serif"]


def project(coords) -> np.ndarray:
    a = np.asarray(coords, dtype=float)
    x, y = N.TO_M(a[:, 0], a[:, 1])
    return np.column_stack([x, y])


def duration(seconds: float) -> str:
    m, s = divmod(round(seconds), 60)
    return f"{m}分{s:02d}秒"


def signed_duration(seconds: float) -> str:
    return ("＋" if seconds >= 0 else "−") + duration(abs(seconds))


# ---------------------------------------------------------------- 背景（陸・海・道路）
@lru_cache(maxsize=1)
def coast_polygons():
    """OSM の海岸線（natural=coastline）から陸と海の多角形を作る。海岸線の進行方向の左側が陸という OSM の規則で判定する。"""
    data = json.loads((D.RAW / "osm_coastline.json").read_text(encoding="utf-8"))
    lines = [LineString(project([(p["lon"], p["lat"]) for p in e["geometry"]])) for e in data["elements"] if len(e["geometry"]) > 1]
    (x0, y0), (x1, y1) = project([(136.79, 34.42), (136.96, 34.58)])   # 取得範囲（data_loader）の内側
    frame = box(x0, y0, x1, y1)
    polys = list(polygonize(unary_union([ln.intersection(frame) for ln in lines] + [frame.boundary])))
    out = []
    for pg in polys:
        # 多角形の境界上にある海岸線の 1 か所で、海岸線の左側（陸側）に少しずらした点が多角形の内側にあれば陸とする
        is_land = False
        for ln in lines:
            shared = pg.boundary.intersection(ln)
            if shared.length < 1.0:
                continue
            q = shared.interpolate(shared.length / 2)
            pos = ln.project(q)
            a, b = ln.interpolate(max(pos - .5, 0)), ln.interpolate(min(pos + .5, ln.length))
            dx, dy = b.x - a.x, b.y - a.y
            norm = (dx * dx + dy * dy) ** .5 or 1.0
            left = Point(q.x - dy / norm * .8, q.y + dx / norm * .8)
            is_land = pg.contains(left)
            break
        out.append((pg, is_land))
    return out


def base_map(segments: dict, lo, hi, figsize=(6.1, 5.7)):
    fig, ax = plt.subplots(figsize=figsize)
    view = box(lo[0], lo[1], hi[0], hi[1])
    ax.add_patch(plt.Rectangle(lo, hi[0] - lo[0], hi[1] - lo[1], color=SEA, zorder=0))
    for pg, is_land in coast_polygons():
        if is_land and pg.intersects(view):
            ax.fill(*pg.exterior.xy, color=LAND, lw=0, zorder=0.5)
    for s in segments.values():
        if s["category"] != "road":
            continue
        xy = project(s["coords"])
        if xy[:, 0].max() < lo[0] or xy[:, 0].min() > hi[0] or xy[:, 1].max() < lo[1] or xy[:, 1].min() > hi[1]:
            continue
        ax.plot(*xy.T, color="#b4b4b4" if s["highway"] == "trunk" else ROAD, lw=1.6 if s["highway"] == "trunk" else .7, zorder=1)
    ax.set(xlim=(lo[0], hi[0]), ylim=(lo[1], hi[1]), aspect="equal")
    ax.axis("off")
    w = hi[0] - lo[0]
    bar = 200 if w < 2500 else 500
    bx, by = lo[0] + w * .04, lo[1] + (hi[1] - lo[1]) * .04
    ax.plot([bx, bx + bar], [by, by], color="#333", lw=2.5, solid_capstyle="butt", zorder=12)
    ax.text(bx + bar / 2, by + (hi[1] - lo[1]) * .015, f"{bar} m", ha="center", fontsize=8, zorder=12)
    return fig, ax


def view_bounds(line_groups, pad=95, min_span=(2200, 1700), factor=1.55):
    """全経路を含み、縦横の最小幅をそろえた表示範囲（全経路カードで共通の規則）。"""
    xy = np.vstack(line_groups)
    lo, hi = xy.min(axis=0) - pad, xy.max(axis=0) + pad
    center = (lo + hi) / 2
    span = np.maximum((hi - lo) * factor, min_span)
    return center - span / 2, center + span / 2


# ---------------------------------------------------------------- 経路の重ね描き
def route_lines(prob, path):
    return [(prob.arcs[i].seg, prob.arcs[i].coords) for i in path]


def road_pieces(segments: dict, lines_by_label: dict):
    """元の道路形状を全経路の端点で分割し、各小区間をどの経路が通るかを求める（道路 ID だけで重複を判定しない）。"""
    spans = defaultdict(lambda: defaultdict(list))
    roads = {}
    for label, lines in lines_by_label.items():
        for sid, coords in lines:
            road = roads.setdefault(sid, LineString(project(segments[sid]["coords"])))
            ends_xy = project([coords[0], coords[-1]])
            assert max(road.distance(Point(xy)) for xy in ends_xy) < .5
            ends = sorted(road.project(Point(xy)) for xy in ends_xy)
            if ends[1] - ends[0] > .001:
                spans[sid][label].append(ends)
    pieces = []
    for sid, by_label in spans.items():
        cuts = sorted({x for iv in by_label.values() for a in iv for x in a})
        for a, b in zip(cuts, cuts[1:]):
            if b - a < 1e-8:
                continue
            mid = (a + b) / 2
            present = [lab for lab, iv in by_label.items() if any(lo <= mid <= hi for lo, hi in iv)]
            if present:
                pieces.append((np.asarray(substring(roads[sid], a, b).coords), present))
    return pieces


def paint_pieces(ax, pieces, gamma=False):
    """重複する区間は線幅を段階的に変えて重ね、各経路の色が残るようにする。"""
    layers = []
    for line, present in pieces:
        if gamma:
            visible = ["g_common"] if len(present) == 2 else present
        else:
            visible = [x for x in ("shortest",) if x in present]
            visible += ["common"] if ("off" in present and "on" in present) else [x for x in ("off", "on") if x in present]
            visible += ["ride"] if "ride" in present else []
        layers.append((line, visible))
    for rank in range(max(len(v) for _, v in layers)):
        for line, visible in layers:
            if rank >= len(visible):
                continue
            label = visible[rank]
            width = 3.0 if gamma else 2.0 + 2.1 * (len(visible) - rank - 1)
            ax.plot(*line.T, color=COLORS[label], lw=width, linestyle=(0, (4, 2.6)) if label == "off" else "-",
                    solid_capstyle="round", dash_capstyle="butt", zorder=3 + rank)


def endpoints(ax, lines, names):
    for coords, at, label, marker in [(lines[0][1], 0, f"出発：{names[0]}", "o"), (lines[-1][1], -1, f"到着：{names[1]}", "s")]:
        xy = project([coords[at]])[0]
        ax.scatter(*xy, c="#222", s=35, marker=marker, edgecolors="white", linewidths=.8, zorder=10)
        ax.annotate(label, xy, xytext=(6, 6), textcoords="offset points", fontsize=9.5,
                    bbox={"fc": "white", "ec": "none", "alpha": .94}, zorder=11)


# ---------------------------------------------------------------- HTML の部品
def figure_html(fig, alt):
    with BytesIO() as buf:
        fig.savefig(buf, format="png", dpi=170, bbox_inches="tight", facecolor="white")
        encoded = base64.b64encode(buf.getvalue()).decode("ascii")
    plt.close(fig)
    return f'<img class="route-map" alt="{escape(alt)}" src="data:image/png;base64,{encoded}">'


def table_html(headers, rows, wrap=False):
    head = "".join(f'<th scope="col">{escape(str(x))}</th>' for x in headers)
    body = "".join("<tr>" + "".join(f'<th scope="row">{escape(str(x))}</th>' if i == 0 else f"<td>{escape(str(x))}</td>"
                                    for i, x in enumerate(row)) + "</tr>" for row in rows)
    cls = "route-table wrap" if wrap else "route-table"
    return f'<div class="route-table-scroll"><table class="{cls}"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def legend_html(labels):
    items = []
    for key, label in labels:
        if key == "target":
            symbol = '<i class="legend-diamond"></i>'
        else:
            style = "dashed" if key == "off" else "solid"
            symbol = f'<i class="legend-line" style="border-top:3px {style} {COLORS[key]}"></i>'
        items.append(f"<span>{symbol}{label}</span>")
    return '<div class="route-legend">' + "".join(items) + "</div>"


def map_column(fig, alt, labels, overlap=False):
    return ('<div class="route-map-column">' + figure_html(fig, alt) + legend_html(labels)
            + ('<p class="route-caption">重複区間は線幅を変え、各モードの色を重ねて表示。</p>' if overlap else "")
            + f'<p class="route-credit">{CREDIT}</p></div>')


def sensitivity_bars(panels, total):
    """panels = [(タイトル, 記号, [(値, 組数)], 現行値, 色)]。同じ 0〜100% の尺度の横棒。"""
    out = []
    for title, symbol, values, current, color in panels:
        rows = []
        for v, count in values:
            label = f"{symbol} = {v:.2f}" + ("（現行）" if v == current else "")
            c = color if v == current else "#888"
            rows.append(f'<div class="sensitivity-row"><span>{label}</span><span style="background:#e5e7eb">'
                        f'<span style="display:block;background:{c};width:{100 * count / total:.2f}%;height:16px"></span></span>'
                        f"<strong>{count}組</strong></div>")
        out.append(f'<section class="sensitivity-panel"><b>{title}</b>' + "".join(rows)
                   + '<div class="sensitivity-axis"><span>0%</span><span>50%</span><span>100%</span></div></section>')
    return "".join(out)


def coverage_svg(rated_share, coverage, rated_label, cover_label):
    w1, w2 = 500 * rated_share, 500 * coverage
    return (f'<div class="coverage-bars"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 920 205" role="img" aria-label="{escape(rated_label)} {rated_share:.1%}、'
            f'{escape(cover_label)} {coverage:.1%}"><rect width="920" height="205" fill="white"/>'
            f'<text x="10" y="75" font-size="18">{escape(rated_label)}</text><rect x="300" y="55" width="500" height="30" fill="#e5e7eb"/>'
            f'<rect x="300" y="55" width="{w1:.1f}" height="30" fill="#2463a6"/><text x="815" y="77" font-size="19">{rated_share:.1%}</text>'
            f'<text x="10" y="135" font-size="18">{escape(cover_label)}</text><rect x="300" y="115" width="500" height="30" fill="#e5e7eb"/>'
            f'<rect x="300" y="115" width="{w2:.1f}" height="30" fill="#2463a6"/><text x="815" y="137" font-size="19">{coverage:.1%}</text>'
            '<path d="M300 155H800" stroke="#555"/><text x="300" y="180">0%</text><text x="550" y="180" text-anchor="middle">50%</text>'
            '<text x="800" y="180" text-anchor="end">100%</text></svg></div>')


# ---------------------------------------------------------------- 経路カード
def solve_example(ctx: dict, key: str) -> dict:
    """1 組の 3 モード（＋優先経由 ON）を解き、表・本文に使う値をまとめる。

    ctx: segments, ratings, via_points, pairs（{組: pair}）, od, params, corridor_of
    """
    import routing as R
    pr = ctx["pairs"][key]
    prob = R.RoutingProblem(ctx["segments"], ctx["ratings"], pr["o"], pr["g"])
    res = R.recommend(prob, ctx["params"], ctx["via_points"])
    paths = {"shortest": res["shortest"]["path"], "ride": res["ride"]["path"], "off": res["tour"]["path"], "on": res["tour_via"]["path"]}
    m = {k: prob.measure(p, ctx["params"]) for k, p in paths.items()}
    passed = sorted({ctx["corridor_of"][s] for s in prob.segment_ids(paths["on"]) if s in ctx["via_points"]})
    return {"key": key, "prob": prob, "res": res, "paths": paths, "m": m, "via_differs": paths["on"] != paths["off"],
            "passed": passed, "names": (ctx["od"][pr["origin"]]["name"], ctx["od"][pr["dest"]]["name"]),
            "limit": res["_limit_s"], "cap": res["_cap_s"],
            "cost": {"ride": res["ride"]["cost"], "tour": res["tour"]["cost"], "on": res["tour_via"]["cost"],
                     "short_ride": prob.path_cost(paths["shortest"], ctx["params"], "ride"),
                     "short_tour": prob.path_cost(paths["shortest"], ctx["params"], "tour")}}


def example_card(ctx: dict, ex: dict, features_html: str, extra_html: str = "", save_to=None) -> str:
    prob, paths = ex["prob"], ex["paths"]
    labels_used = ["shortest", "ride", "off"] + (["on"] if ex["via_differs"] else [])
    lines = {k: route_lines(prob, paths[k]) for k in labels_used}
    if not ex["via_differs"]:
        lines["on"] = lines["off"]
    pieces = road_pieces(ctx["segments"], lines)
    lo, hi = view_bounds([project(c) for ls in lines.values() for _, c in ls])
    fig, ax = base_map(ctx["segments"], lo, hi)
    paint_pieces(ax, pieces)
    endpoints(ax, lines["shortest"], ex["names"])
    vline = N.metric_lines(ctx["segments"])
    for cid in ex["passed"]:
        sid = next(s for s, c in ctx["corridor_of"].items() if c == cid and s in ctx["via_points"])
        pt = vline[sid].interpolate(ctx["via_points"][sid])
        ax.scatter(pt.x, pt.y, marker="D", c=COLORS["on"], s=34, edgecolors="white", linewidths=.9, zorder=9)
    labels = [("shortest", "最短"), ("ride", "走行快適"), ("common", "観光 ON/OFF共通")]
    if ex["via_differs"]:
        labels += [("off", "観光 OFFのみ"), ("on", "観光 ONのみ")]
    if ex["passed"]:
        labels += [("target", "経由した基準点")]
    m = ex["m"]
    rows = ([("最短", "shortest"), ("観光（OFF）", "off"), ("観光（ON）", "on"), ("走行快適", "ride")] if ex["via_differs"]
            else [("最短", "shortest"), ("観光優先", "off"), ("走行快適", "ride")])
    table = table_html(["推薦", "距離（m）", "推定時間", "曲がる回数", "観光3の時間", "走行1の時間"],
                       [[lab, f"{m[k]['length_m']:,.0f}", duration(m[k]["time_s"]), m[k]["turns"], duration(m[k]["S3_s"]),
                         duration(m[k]["R1_s"])] for lab, k in rows])
    right = ('<div class="route-details"><h4>経路比較</h4>' + table + "<h4>経路の特徴・推薦理由</h4>" + features_html
             + extra_html + "</div>")
    alt = f"{ex['names'][0]}から{ex['names'][1]}までの推薦経路"
    if save_to is not None:                      # README 用に同じ地図を保存する
        fig.savefig(save_to, dpi=150, bbox_inches="tight", facecolor="white")
    return f'<div class="route-card" data-route="{ex["key"]}">' + map_column(fig, alt, labels, True) + right + "</div>"


def gamma_card(ctx: dict, key: str, g_base: float, g_alt: float, right_html_fn) -> tuple[str, dict]:
    """係数 γ を変えたときの観光優先経路（優先経由 OFF）を比べる。"""
    import routing as R
    pr = ctx["pairs"][key]
    prob = R.RoutingProblem(ctx["segments"], ctx["ratings"], pr["o"], pr["g"])
    vals, lines = {}, {}
    for tag, g in (("g_base", g_base), ("g_alt", g_alt)):
        p = R.params_with(gamma=g)
        res = R.recommend(prob, p)
        mm = prob.measure(res["tour"]["path"], p)
        vals[g] = {"time": mm["time_s"], "tour3": mm["S3_s"], "r1": mm["R1_s"]}
        lines[tag] = route_lines(prob, res["tour"]["path"])
    pieces = road_pieces(ctx["segments"], lines)
    lo, hi = view_bounds([project(c) for ls in lines.values() for _, c in ls], pad=180, factor=1.2)
    fig, ax = base_map(ctx["segments"], lo, hi)
    paint_pieces(ax, pieces, gamma=True)
    endpoints(ax, lines["g_base"], (ctx["od"][pr["origin"]]["name"], ctx["od"][pr["dest"]]["name"]))
    html = ('<div class="route-card" data-route="gamma">'
            + map_column(fig, "係数による観光経路の比較", [("g_base", f"γ = {g_base:.2f}のみ"), ("g_alt", f"γ = {g_alt:.2f}のみ"),
                                                         ("g_common", "両係数の共通区間")])
            + '<div class="route-details">' + right_html_fn(vals) + "</div></div>")
    return html, vals
