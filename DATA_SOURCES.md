# データの出典と利用条件

リポジトリには **生データを含めない**（`data/raw/` は Git 管理外）。`src/data_loader.py` の取得関数で各提供元から取得する。
リポジトリに含めるのは、生データから作った ID 表・出発地／目的地の表・道路の評価（`data/reference/`）と、分析結果（`results/`）である。
利用条件は 2026-11-30 に各提供元のページで確認した（下記）。

## 1. オープンデータ

| データ | 提供元・URL | 取得日 | 利用条件 | 使い方 |
|---|---|---|---|---|
| 道路（形状・種別・一方通行など） | OpenStreetMap（Overpass API） | 2026-11-22 | [ODbL 1.0](https://www.openstreetmap.org/copyright) | 道路網の骨格 |
| 駅・旅客船ターミナル・観光施設、定期船航路 | OpenStreetMap（Overpass API） | 2026-11-30 | ODbL 1.0 | 出発地・目的地 |
| 海岸線 | OpenStreetMap（Overpass API） | 2026-11-30 | ODbL 1.0 | 解説資料の地図の背景（陸と海の塗り分け） |
| 道路（N13、2024 年度、メッシュ 5136） | [国土数値情報 道路データ](https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-N13-2024.html)（国土交通省） | 2026-11-14 | オープンデータ（CC BY 4.0）。[国土数値情報ダウンロードサイトコンテンツ利用規約（政府標準利用規約準拠版）](https://nlftp.mlit.go.jp/ksj/other/agreement_01.html) | 幅員区分（参考属性） |
| 令和3年度 全国道路・街路交通情勢調査 一般交通量調査 箇所別基本表（三重県） | [道路交通センサス](https://www.mlit.go.jp/road/census/r3/index.html)（国土交通省） | 2026-11-14 | [国土交通省ウェブサイトの利用条件](https://www.mlit.go.jp/link.html)（公共データ利用規約 第1.0版 に準拠） | 交通量・規制速度（参考属性） |

### 出典の表示
- 道路網・地点・地図：© OpenStreetMap contributors（データは ODbL 1.0 で提供）
- 「国土数値情報（道路データ）」（国土交通省）（https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-N13-2024.html）を加工して作成
- 「令和3年度 全国道路・街路交通情勢調査 一般交通量調査」（国土交通省）（https://www.mlit.go.jp/road/census/r3/index.html）を加工して作成

### 注意
- **OSM 由来の派生データ**（`data/reference/segment_id_registry.json`、`corridors.csv`、`od_points.csv` のうち OSM の地点、`results/` の経路・図）は
  OSM を加工したデータベース・成果物である。ODbL の条件（出典表示、派生データベースを公開する場合は同じライセンス）に従う。
- 加工したデータを、国・提供元が作成したかのように示さない。
- Overpass API の公開インスタンスには利用上限がある。取得関数は 1 回の取得結果を保存して再利用する。
- 解説資料（`docs/index.html`）の地図には外部のタイル画像を埋め込んでいない。背景は OSM の海岸線と道路網から描いている。
- `docs/route_explorer.html` は、閲覧時にブラウザが地理院タイル（淡色地図）を直接読み込む（画像は HTML に埋め込まない）。地理院タイルをウェブサイトでリアルタイムに読み込む利用は、出典の明示のみで申請不要とされている（[国土地理院 地理院タイル一覧](https://maps.gsi.go.jp/development/ichiran.html)）。

## 2. 公開ページで所在地を確認した地点

`data/reference/od_points.csv` のうち `source` が URL の地点は、観光協会等の公開ページで施設の所在地を確認し、公開地図上の代表点を座標とした。
座標は施設の代表点であり、入口や駐車場の位置ではない。

## 3. 本プロジェクトで作成したデータ（チーム作成物を含む）

| ファイル | 内容 | 作成 |
|---|---|---|
| `data/reference/segment_id_registry.json` | 区間の形状ハッシュ → 区間 ID | OSM から自動生成 |
| `data/reference/corridors.csv` | 通り ID → 区間 ID の並び | 規則で自動生成した初期案に、評価の過程での分割・追加を反映 |
| `data/reference/road_ratings.csv` | 通りごとの観光・走行の評価（1〜3）、推薦除外・優先経由、根拠のメモ | **チームで実施した道路評価**（主に街路画像（ストリートビュー）・地図・規制速度など、道路そのものの公開情報をもとに人が判断） |
| `data/reference/census_sections_toba.geojson` | 道路交通センサスの調査区間番号ごとの参照線（25 区間） | **チームメンバーが作成した道路交通マップから取り出した参照線**（作成方法の詳細は未確認） |
| `data/reference/od_points.csv` | 出発地・目的地 | OSM と公開ページから作成（`scripts/build_od_points.py`） |

> 公開前の確認事項：チーム作成物（`road_ratings.csv`・`census_sections_toba.geojson`）の公開について、作成に関わったメンバーの了承を得ること。
