"""計算済みの推薦経路（results/tables/routes_baseline.*）を、ブラウザで切り替えて見られる HTML にする。

    uv run python scripts/run_analysis.py routes     # 経路の計算
    uv run python scripts/build_route_explorer.py    # → docs/route_explorer.html

背景地図は地理院タイル（淡色地図）をブラウザで直接読み込む（画像は HTML に埋め込まない）。Leaflet は CDN から読み込む。
"""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import data_loader as D  # noqa: E402

TEMPLATE = r"""<!doctype html>
<html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Route Explorer</title>
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<style>
:root{--bg:#f6f6f3;--fg:#172429;--card:#fff;--line:#d5d9d7}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.55 "Yu Gothic","Hiragino Sans","Noto Sans JP",Meiryo,sans-serif}
header{padding:12px 16px;background:var(--card);border-bottom:1px solid var(--line)}h1{font-size:18px;margin:0}
header p{margin:2px 0 0;color:#555;font-size:12.5px}
main{display:grid;grid-template-columns:380px 1fr;gap:12px;padding:12px 16px;max-width:1500px;margin:auto}
@media(max-width:820px){main{grid-template-columns:1fr}}
.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px}
label{display:block;font-weight:600;margin:8px 0 4px}select{width:100%;padding:6px;font:inherit}
#map{height:68vh;min-height:420px;border-radius:8px;border:1px solid var(--line)}
table{border-collapse:collapse;width:100%;font-size:12.5px;margin-top:10px;white-space:nowrap}th,td{padding:4px 6px;border-bottom:1px solid var(--line);text-align:right}
th:first-child,td:first-child{text-align:left}.key{display:inline-block;width:18px;height:4px;margin-right:6px;vertical-align:middle;border-radius:2px}
.toggle{display:flex;align-items:center;gap:6px;margin:4px 0;font-weight:400}.note{color:#555;font-size:12px;margin-top:10px}
</style></head><body>
<header><h1>観光・走行を考慮した経路推薦（鳥羽）</h1>
<p>交通拠点 → 観光地点の片道。最短時間・走行快適・観光優先（＋優先経由 ON）を比較。数値は推定値（速度 15 km/h、方向変化 1 回 5 秒）。</p></header>
<main><aside class="card">
<label for="origin">出発（交通拠点）</label><select id="origin"></select>
<label for="dest">行き先（観光地点）</label><select id="dest"></select>
<label>表示する経路</label><div id="toggles"></div>
<table><thead><tr><th>経路</th><th>所要</th><th>差</th><th>観光3</th><th>走行1</th></tr></thead><tbody id="rows"></tbody></table>
<p class="note">観光3・走行1：評価が 3（観光）・1（走行）の道を走る秒数。未評価の道は暫定値（観光 2、走行は国道 1・その他 2）。</p>
<p class="note">道路・地点：© OpenStreetMap contributors（ODbL）。背景：<a href="https://maps.gsi.go.jp/development/ichiran.html">地理院タイル（淡色地図）</a>。</p>
</aside><section><div id="map" aria-label="経路の地図"></div></section></main>
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script>
const D=__DATA__;
const MODES=[["shortest","最短時間","#404040",7],["ride","走行快適","#1a9850",5.5],["tour","観光優先","#e66101",4],["tour_via","観光優先（優先経由あり）","#762a83",2.5]];
const $=id=>document.getElementById(id);const on={shortest:true,ride:true,tour:true,tour_via:false};
const fmt=t=>Math.floor(t/60)+"分"+String(Math.round(t%60)).padStart(2,"0")+"秒";
const map=L.map("map",{maxZoom:18}).setView([34.48,136.85],14);
L.tileLayer("https://cyberjapandata.gsi.go.jp/xyz/pale/{z}/{x}/{y}.png",{maxZoom:18,attribution:'<a href="https://maps.gsi.go.jp/development/ichiran.html">地理院タイル</a> | © OpenStreetMap contributors'}).addTo(map);
L.control.scale({imperial:false}).addTo(map);
const layer=L.layerGroup().addTo(map);
const hubs=Object.keys(D.points).filter(k=>D.points[k].kind==="hub");
hubs.forEach(k=>$("origin").add(new Option(D.points[k].name,k)));
MODES.forEach(([m,label,color])=>{const l=document.createElement("label");l.className="toggle";
 l.innerHTML=`<input type="checkbox" ${on[m]?"checked":""}><i class="key" style="background:${color}"></i>${label}`;
 l.firstChild.onchange=e=>{on[m]=e.target.checked;draw(false)};$("toggles").appendChild(l)});
function fillDest(){const o=$("origin").value;$("dest").replaceChildren();
 Object.keys(D.routes).filter(k=>k.startsWith(o+"-")).forEach(k=>{const d=k.split("-")[1];$("dest").add(new Option(D.points[d].name,d))})}
function draw(fit){layer.clearLayers();const key=$("origin").value+"-"+$("dest").value,r=D.routes[key];$("rows").replaceChildren();if(!r)return;
 const bb=L.latLngBounds([]);
 MODES.forEach(([m,label,color,w])=>{const x=r[m];if(!x)return;const ll=x.c.map(([lon,lat])=>[lat,lon]);ll.forEach(p=>bb.extend(p));
  if(on[m])L.polyline(ll,{color,weight:w,opacity:.95,dashArray:m==="tour_via"?"6 4":null}).bindTooltip(label).addTo(layer);
  const tr=document.createElement("tr");tr.innerHTML=`<td><i class="key" style="background:${color}"></i>${label}</td><td>${fmt(x.t)}</td><td>${x.t-r.shortest.t>0.5?"+"+fmt(x.t-r.shortest.t):"―"}</td><td>${Math.round(x.s3)}秒</td><td>${Math.round(x.r1)}秒</td>`;$("rows").appendChild(tr)});
 for(const k of key.split("-")){const p=D.points[k];L.circleMarker([p.lat,p.lon],{radius:7,color:"#000",weight:2,fillColor:p.kind==="hub"?"#000":"#fff",fillOpacity:1}).bindTooltip(p.name,{permanent:true,direction:"top"}).addTo(layer)}
 if(fit)map.fitBounds(bb,{padding:[30,30]})}
$("origin").onchange=()=>{fillDest();draw(true)};$("dest").onchange=()=>draw(true);
$("origin").value="H01";fillDest();$("dest").value="S21";draw(true);
</script></body></html>
"""


def main():
    routes = json.loads((ROOT / "results/tables/routes_baseline.json").read_text(encoding="utf-8"))
    metrics = {}
    for r in csv.DictReader((ROOT / "results/tables/routes_baseline.csv").open(encoding="utf-8")):
        metrics[r["pair"], r["mode"]] = r
    data = {"points": {k: {"name": v["name"], "kind": v["kind"], "lon": v["lon"], "lat": v["lat"]} for k, v in D.load_od_points().items()},
            "routes": {}}
    for pair, modes in routes.items():
        data["routes"][pair] = {}
        for m, v in modes.items():
            mt = metrics[pair, m]
            data["routes"][pair][m] = {"c": [[round(x, 5), round(y, 5)] for x, y in v["coords"]], "t": float(mt["time_s"]),
                                       "s3": float(mt["S3_s"]), "r1": float(mt["R1_s"])}
    out = ROOT / "docs/route_explorer.html"
    out.write_text(TEMPLATE.replace("__DATA__", json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")),
                   encoding="utf-8")
    print(out, round(out.stat().st_size / 1e6, 2), "MB")


if __name__ == "__main__":
    main()
