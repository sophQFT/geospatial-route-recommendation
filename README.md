# geospatial-route-recommendation

**観光的魅力と走行快適性を考慮した制約付き経路推薦**（三重県鳥羽市、オープンデータ）

小型モビリティ（最高速度 20 km/h 程度で車道を走る電動の小型車両や自転車）で、駅や港から観光地へ向かう片道について、
**最短時間・観光優先・走行快適** の 3 本の経路を推薦する。所要時間と道路の評価を秒単位の費用にまとめ、遠回りと走行負担の上限のもとで
最小化する問題として定式化し、資源制約付き最短路問題として厳密に解く。

📄 **解説資料：<https://sophqft.github.io/geospatial-route-recommendation/>**（数式、推薦経路の地図、推薦理由、感度分析、検証）

## 成果の概要

| 項目 | 内容 |
|---|---|
| データ統合と道路網 | OpenStreetMap から車道 2,368 区間の有向グラフを構築し、国土数値情報（幅員区分）・道路交通センサス（交通量）を位置照合で結合。探索の単位（区間）と人手評価の単位（通り、942 本）を分け、区間 ID を形状のハッシュで固定 |
| 定式化 | $J_{\rm tour}=T-\gamma S_3+\delta S_1$、$J_{\rm ride}=T+\alpha R_1-\beta R_3$ を、$T\le\min(1.3T_0,\,T_0+300)$ と走行負担の上限のもとで最小化。推薦理由を各項の増減で説明できる |
| アルゴリズム | 向き付き道路区間を状態とする探索（方向変化の時間を正確に扱う）と、パレート優越で候補を絞る多重ラベル法。優先経由地点を通す A* 型探索 |
| 感度分析と評価対象の選定 | 推薦に影響する通りは一部に集中（942 本中 83 本）。影響度の高い順に 80 本を評価すると、全通り評価時と推薦経路が 92.6% 一致（ランダムでは 63.6%） |
| 検証 | 全列挙できた 60 組（38,583 経路）で最適値が一致。全 119 組で制約と費用の式を確認。pytest 22 件 |

![推薦経路の例（解説資料より）](docs/assets/example_route.png)

## リポジトリ構成

```
├── docs/                         GitHub Pages
│   ├── index.html                解説資料（notebooks/route_recommendation.ipynb をコード非表示で書き出したもの）
│   └── route_explorer.html       119 組の推薦経路を切り替えて見られる地図
├── notebooks/
│   └── route_recommendation.ipynb  解説資料のもと（図表・数値はすべてこの Notebook で計算）
├── src/
│   ├── routing.py                経路推薦アルゴリズム（最短時間・多重ラベル法・優先経由・枝刈り）
│   ├── network.py                OSM → 道路区間・通り・有向グラフ、N13・交通センサスの結合
│   ├── road_scoring.py           通りの評価 → 区間の評価（未評価の暫定値）
│   ├── sensitivity.py            係数の感度、通りの影響度、評価対象の選び方の比較
│   ├── validation.py             全列挙による検証
│   ├── data_loader.py            オープンデータの取得と参照データの読み込み
│   └── report.py                 解説資料の地図・表
├── scripts/                      run_analysis.py（感度分析・選定実験）、run_validation.py、build_docs.py ほか
├── tests/                        pytest（格子状の道路網での全列挙照合、一方通行・除外・優先経由、ID の再現性など）
├── data/reference/               区間 ID 表・通り ID 表・出発地／目的地・道路評価
├── results/tables/               感度分析・選定実験・検証の結果
└── DATA_SOURCES.md               データの出典と利用条件
```

## アルゴリズムの要点

- **状態**：交差点ではなく「いま通っている向き付きの道路区間」を探索の状態とする。同じ交差点でも、どの道路から入ったかで方向変化の時間が変わるためである。
- **多重ラベル法**：各状態に（費用、所要時間、走行負担）の組を複数保持し、すべての指標で他に劣らない候補だけを残す。候補は費用の小さい順に取り出すため、
  最初に目的地に到達した候補が制約を満たす最適解になる（区間の費用は正）。最短時間経路の費用を上界とし、上限を超える候補は作らない。
- **実装**：[`src/routing.py`](src/routing.py) の `RoutingProblem.constrained`（多重ラベル法）、`RoutingProblem.via_route`（優先経由）、`recommend`。

## 実行方法

```bash
uv sync                                                    # Python 3.12 / uv
uv run python -c "import sys; sys.path.insert(0, 'src'); import data_loader as D; D.fetch_all()"   # 生データの取得
uv run python scripts/build_od_points.py                   # 出発地・目的地（data/reference/od_points.csv）
uv run python scripts/run_analysis.py                      # 係数の感度・影響度・選定実験（約 40 分、一部並列）
uv run python scripts/run_validation.py                    # アルゴリズムの検証（約 10 分）
uv run jupyter nbconvert --to notebook --execute --inplace notebooks/route_recommendation.ipynb
uv run python scripts/build_docs.py                        # docs/index.html を作成
uv run pytest                                              # テスト
```

区間 ID を道路評価の時点と一致させるには、2026-11-22 時点の OSM（`data/raw/osm_roads_2026-11-22.osm`）が必要である（[data/README.md](data/README.md)）。

## データ

OpenStreetMap、国土数値情報（道路）、道路交通センサス（令和3年度）、観光協会等の公開ページ、およびチームが公開道路情報（街路画像・地図・規制速度など）を
もとに行った道路評価（通り 112 本）を用いる。出典と利用条件は [DATA_SOURCES.md](DATA_SOURCES.md)。

チームで取り組んだデータ分析の演習で扱ったテーマを、公開データと上記の道路評価だけを用いて個人のプロジェクトとして再構成したものであり、
演習で扱った非公開のデータや結果は含まない。

## 限界

係数・速度は仮定値であり、利用者の選好データによる推定や所要時間の実測は行っていない。推薦が利用者にとって良いか、交通環境として安全かは検証していない。
道路評価は人の主観に依存し、評価したのは全体の 12% である。一方通行・通行可否は OpenStreetMap の情報に基づく。

## ライセンス

ソースコードは [MIT License](LICENSE)。データ（OpenStreetMap、国土数値情報、道路交通センサスほか）と、それらから作成したデータ・図は、
それぞれの出典の利用条件に従う（[DATA_SOURCES.md](DATA_SOURCES.md)。OpenStreetMap 由来のデータは ODbL）。
