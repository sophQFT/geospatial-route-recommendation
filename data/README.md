# data/

| フォルダ | 内容 | Git 管理 |
|---|---|---|
| `raw/` | 各提供元から取得した生データ（OSM、国土数値情報 N13、道路交通センサス）。`src/data_loader.py` の取得関数で作る | 対象外 |
| `reference/` | 分析の再現に必要な ID 表・地点・道路の評価 | 管理対象 |

## 生データの取得方法

```bash
uv run python -c "import sys; sys.path.insert(0, 'src'); import data_loader as D; D.fetch_all()"
```

Overpass API の公開インスタンスには利用上限があるため、取得関数では取得結果を保存して再利用する。

取得されるファイル

| ファイル | 内容 |
|---|---|
| `osm_roads_2026-11-22.osm` | 道路（評価時点のスナップショット）。**同じ区間 ID を再現するにはこの時点のデータが必要**。最新の OSM から作ると、形状が変わった区間に新しい ID が振られ、評価が付かない |
| `osm_pois.json` / `osm_ferry_routes.json` | 駅・港・観光施設、定期船航路 |
| `osm_coastline.json` | 海岸線（解説資料の地図の背景） |
| `N13-24_5136_GEOJSON.zip` | 国土数値情報 道路（2024 年度、メッシュ 5136） |
| `census_mie_r3.csv` | 道路交通センサス 令和3年度 箇所別基本表（三重県、Shift_JIS） |

評価時点の OSM スナップショットは Overpass API の `[date:"2026-11-22T00:00:00Z"]` 指定（attic クエリ）で取得し直せる可能性があるが、
未確認である。

## reference/ の列

`road_ratings.csv`

| 列 | 意味 |
|---|---|
| `corridor_id` | 通り ID（`corridors.csv` と対応） |
| `ride` / `scenic` | 走行・観光の評価（1〜3、空欄＝未評価） |
| `tag_scenery` / `tag_townscape` | 観光 3 の理由（景観／町並み・店） |
| `needs_discussion` | 評価者が基準の当てはめに迷った通り（点数はそのまま使用） |
| `exclude` / `priority_via` | 推薦除外／優先経由 |
| `note` | 根拠のメモ。「記録1／記録2」は、同じ通りに 2 つの評価記録があり点数が食い違ったもの |

`od_points.csv`：`point_id`（H＝交通拠点、S＝観光地点）、`name`、`kind`、`lon`、`lat`、`area`（mainland／toshijima）、`source`（OSM の要素 ID または参照した公開ページ）
