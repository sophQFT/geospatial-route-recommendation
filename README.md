# 観光的魅力と走行快適性を考慮した経路推薦

Geospatial Route Recommendation | 三重県鳥羽市

企業との共同プロジェクトにおいて、観光向け小型モビリティの利用促進を目的としたデータ分析および経路推薦手法の検討に取り組んだ。本リポジトリは、その過程で構築した道路ネットワーク、経路推薦アルゴリズム、感度分析の手法を公開用に再構成したものである。機密保持のため、企業提供データを除外し、一部の分析条件を変更している。

駅や港から観光地へ向かう小型モビリティの移動を対象とし、**最短時間・観光優先・走行快適**の3種類の経路を推薦する。移動時間と道路評価を考慮した資源制約付き最短路問題として定式化し、経路探索および感度分析を行う。

## 成果物

- **[経路推薦アルゴリズムの詳細解説](https://sophqft.github.io/geospatial-route-recommendation/)** — 数理モデル、探索手法、推薦理由、感度分析、検証結果
- **[推薦経路の閲覧](https://sophqft.github.io/geospatial-route-recommendation/route_explorer.html)** — 119組の出発地・目的地に対する推薦経路の比較
- [分析・解説Notebook](notebooks/route_recommendation.ipynb) ｜ [経路推薦アルゴリズムの実装](src/routing.py)

**その他の技術成果：[ML / Math Learning Notes](https://github.com/sophQFT/ml-math-learning-notes)** — 機械学習・生成モデル・LLM・数理統計の解説資料と技術検証

![推薦経路の比較例](docs/assets/example_route.png)

## 主な技術的成果

### 1. 地理空間データの統合と道路ネットワークの構築

OpenStreetMapの車道2,368区間から有向グラフを構築し、国土数値情報の幅員区分と道路交通センサスの交通量を参考属性として結合した。経路探索の単位（道路区間）と人手評価の単位（942通り）を分離し、道路形状のハッシュによる区間ID管理を行った。

### 2. 制約付き経路推薦アルゴリズム

所要時間、観光的魅力、走行快適性を考慮した目的関数と制約条件を設定した。有向道路区間を探索状態とすることで方向変化の加算時間を扱い、パレート支配に基づく多重ラベル法で制約付き経路を探索する。優先経由地点を考慮する探索も実装した。

### 3. 感度分析による評価対象道路の選定

道路評価の変化が推薦結果に与える影響を分析した。設定した感度分析条件では、942通りのうち83通りで推薦経路に変化が生じた。

全道路にシミュレーション上の参照評価を付与した場合の推薦経路を基準とし、評価対象を80通りに制限した比較実験では、影響度順の選定で92.6%、ランダム選定で63.6%の経路一致率を得た。これは設定した実験条件での評価効率を示すものであり、実際の利用者の満足度や推薦精度を測定した結果ではない。

### 4. アルゴリズムの検証

119組のうち、時間上限内の単純経路（交差点を再訪しない経路）の全列挙が完了した60組、計38,583経路について、3種類の推薦の最適値が列挙結果と一致した。全119組について、各モードに適用される制約および費用の計算を検証した。pytestによる22件のテストも実施した。

詳細は[解説資料](https://sophqft.github.io/geospatial-route-recommendation/)および[検証結果](results/tables/validation_summary.json)を参照。

## 経路推薦の数理モデル

所要時間を T、観光評価が k の道路の走行時間を Sₖ、走行評価が k の道路の走行時間を Rₖ とする。以下の式は既定の係数設定における目的関数であり、費用・時間の単位は秒である。

**観光優先経路**

$$
J_{\mathrm{tour}} = T - \gamma S_3 + \delta S_1
$$

**走行快適経路**

$$
J_{\mathrm{ride}} = T + \alpha R_1 - \beta R_3
$$

両モードに共通する所要時間の上限を、最短時間 T₀ を用いて次のように設定する。

$$
T \leq \min(1.3T_0,\ T_0+300)
$$

観光優先経路には、最短時間経路 P₀ と比較した走行負担の上限も設ける。

$$
R_1(P) \leq R_1(P_0)+\min(30,\ 0.10T_0)
$$

既定の係数は γ = 0.30、δ = 0.20、α = 1.00、β = 0.10 である。方向変化の加算時間、制約、探索の詳細は[解説資料](https://sophqft.github.io/geospatial-route-recommendation/)に記載する。

## 主要なソースコード

| ファイル | 内容 |
|---|---|
| [src/routing.py](src/routing.py) | 最短時間経路、多重ラベル法、優先経由、枝刈り |
| [src/network.py](src/network.py) | 道路区間・通り・有向グラフの構築、公開データの結合 |
| [src/road_scoring.py](src/road_scoring.py) | 道路評価の区間への反映 |
| [src/sensitivity.py](src/sensitivity.py) | 係数の感度分析、道路の影響度、選定手法の比較 |
| [src/validation.py](src/validation.py) | 経路列挙による検証 |
| [src/data_loader.py](src/data_loader.py) | データの取得・読み込み |

そのほか、[scripts/](scripts/) に分析・資料生成用スクリプト、[tests/](tests/) にテスト、[data/](data/) に参照データと取得方法、[results/tables/](results/tables/) に計算結果、[docs/](docs/) に公開用HTMLを格納している。解説HTMLは[Notebook](notebooks/route_recommendation.ipynb)と分析スクリプトで計算した結果を基に生成する。

## 実行方法

Python 3.12 と uv を使用する。

### 簡易的な動作確認

~~~bash
uv sync
uv run pytest
~~~

### 分析全体の再現

~~~bash
uv sync
uv run python -c "import sys; sys.path.insert(0, 'src'); import data_loader as D; D.fetch_all()"
uv run python scripts/build_od_points.py
uv run python scripts/run_analysis.py
uv run python scripts/run_validation.py
uv run jupyter nbconvert --to notebook --execute --inplace notebooks/route_recommendation.ipynb
uv run python scripts/build_docs.py
~~~

感度分析には約40分、検証には約10分を要する（既存の実行環境での参考値）。同じ区間IDと道路評価を再現するには2026年11月22日時点のOSMデータが必要である。同時点のデータをOverpass APIから再取得できるかは未確認であるため、詳細は[data/README.md](data/README.md)を参照。

## 使用データ・限界

OpenStreetMap、国土数値情報（道路）、道路交通センサス（令和3年度）、観光協会等の公開情報、およびチームが公開道路情報に基づいて行った112通りの道路評価を用いる。出発地・目的地は公開地点を使用する。データの出典と利用条件は[DATA_SOURCES.md](DATA_SOURCES.md)に記載する。

道路評価には主観性があり、評価済みの通りは全体の約12%である。係数・速度は仮定値であり、利用者の選好データによる推定や所要時間の実測は行っていない。利用者の満足度や交通環境の安全性も検証していない。一方通行・通行可否はOpenStreetMapの情報に基づく。

## 関連成果 — ML / Math Learning Notes

機械学習・深層学習の数理的な解説資料、論文紹介、実装・技術検証の成果を別のリポジトリにまとめている。

- DSPyによるAIエージェントのツール利用最適化（実行履歴の評価とGEPAによる指示文の改善）
- 変分オートエンコーダ（VAE）の理論とMNISTによる実装例
- 拡散モデル（DDPM）の理論と学習目的関数の導出
- Energy-Based Modelに基づくLLMのハルシネーション検出に関する論文紹介
- Softmax回帰・CNN・数理統計学・統計力学

**[ML / Math Learning Notes — GitHub Repository](https://github.com/sophQFT/ml-math-learning-notes) ｜ [Portfolio Site](https://sophqft.github.io/ml-math-learning-notes/)**

## ライセンス

ソースコードは[MIT License](LICENSE)。データおよび派生データ・図はそれぞれの出典の利用条件に従う。OpenStreetMap由来のデータにはODbLが適用される。詳細は[DATA_SOURCES.md](DATA_SOURCES.md)を参照。
