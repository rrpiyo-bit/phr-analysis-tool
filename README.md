# PHRアプリ 効果分析ダッシュボード

PHRアプリの利用ログと健診結果を掛け合わせ、**アプリ利用が健康指標の改善に寄与しているか**を安定的・再現可能に分析するダッシュボードです。設定ファイルを書き換えるだけでデータソースや集計ルールを変更できるconfig駆動設計を採用しており、分析の半自動化を目指しています。実データへの移行もYAML1行の変更で完了します。

---

## 目次

1. [背景と目的](#背景と目的)
2. [アーキテクチャ](#アーキテクチャ)
3. [分析内容](#分析内容)
4. [技術スタック](#技術スタック)
5. [セットアップ](#セットアップ)
6. [データについて](#データについて)
7. [将来の拡張（Phase2）](#将来の拡張phase2)
8. [注意事項](#注意事項)

---

## 背景と目的

本ツールは、企業の健康保険組合向けPHRアプリを運用する組織において発生した実務課題をベースに設計しました。アプリの導入効果を定期的に報告する必要があるにもかかわらず、毎回手作業でSQLを書いてExcelに集計するという非効率なフローが存在していました。

このツールが解決したい課題は「**安定した分析の半自動化**」です。具体的には以下の3点です。

- 分析担当者がSQLやPythonを書かなくても、設定ファイルの変更だけで集計ロジックを調整できること
- データソース（CSV / SQLite / BigQuery）が変わっても分析コードを一切変更しないこと
- 結果の解釈に必要な統計的な根拠（相関係数・検定・バイアス補正）をダッシュボード上で一覧できること

なお、本プロジェクトはデータアナリストとして従事する家族の実務課題をヒアリングして設計しました。実データは一切使用していません。

---

## アーキテクチャ

分析パイプラインは以下の3層で構成されています。各層の責務を明確に分離することで、データが変わっても分析ロジックを修正しない設計としています。

```
┌─────────────────────────────────────────────────────────────┐
│  設定層  config/                                             │
│                                                             │
│  data_sources.yaml   ← テーブル定義・集計ルール・フィルタ    │
│  metrics_definition.yaml ← 指標の改善方向・基準値           │
│  domain_context.md   ← ドメイン知識・解釈上の注意           │
│                                                             │
│  YAMLを書き換えるだけでデータソースや集計条件に対応          │
└──────────────────────────┬──────────────────────────────────┘
                           │ 読み込み
┌──────────────────────────▼──────────────────────────────────┐
│  データ層  pipeline/loader.py                                │
│                                                             │
│  _load_sqlite()  ← 現在使用中                               │
│  _load_csv()     ← CSV対応（アップロード機能で使用）         │
│  _load_bigquery() ← 実データ移行時に実装                    │
│                                                             │
│  常に pandas DataFrame を返す。分析層はDataFrameしか見ない   │
└──────────────────────────┬──────────────────────────────────┘
                           │ DataFrame
┌──────────────────────────▼──────────────────────────────────┐
│  分析層  pipeline/analysis/                                  │
│                                                             │
│  correlation.py   相関分析（Pearson + Spearman）             │
│  segmentation.py  セグメント別効果分析（Mann-Whitney U）     │
│  trend.py         時系列・コホート分析                       │
│  propensity.py    傾向スコアマッチング                       │
│                                                             │
│  データソースを意識しない。引数はDataFrame、戻り値もDataFrame │
└─────────────────────────────────────────────────────────────┘
                           │
┌──────────────────────────▼──────────────────────────────────┐
│  UI層  app.py  （Streamlit）                                 │
└─────────────────────────────────────────────────────────────┘
```

ディレクトリ構成は以下のとおりです。

```
phr-analysis-tool/
├── config/
│   ├── data_sources.yaml        テーブル定義・集計ルール・フィルタ条件
│   ├── metrics_definition.yaml  健診指標の定義・改善方向・基準値
│   └── domain_context.md        ドメイン知識・解釈上の注意
├── pipeline/
│   ├── loader.py                アダプター層（SQLite/CSV/BigQuery対応）
│   ├── preprocess.py            テーブル結合・分析用データセット構築
│   └── analysis/
│       ├── correlation.py       利用×健診 相関分析
│       ├── segmentation.py      セグメント別効果分析
│       ├── trend.py             時系列・コホート分析
│       └── propensity.py        傾向スコアマッチング
├── data/
│   └── phr_dummy.db             ダミーデータ（SQLite、.gitignore対象）
├── app.py                       Streamlit エントリポイント
├── requirements.txt
└── .env.example
```

---

## 分析内容

ダッシュボードは4つのタブで構成されています。

### 1. 概要タブ
KPIカード（分析対象ユーザー数・健康スコア改善率・高利用ユーザー比率・有意な相関数）とデータ品質確認（欠損値・セグメント分布）を表示します。

### 2. 利用×健診 相関分析
月間平均アクティブ日数と健診指標の改善量（followup − baseline）の相関を分析します。

- **Pearson相関係数**と**Spearman順位相関係数**を併用しています。Pearsonは線形性・正規性を前提とし外れ値の影響を受けやすいため、外れ値に頑健なSpearmanを並行して算出し、両者の乖離からデータの特性を確認できるようにしています。
- 健診14指標すべてについて相関係数とp値を一覧表示します。

### 3. セグメント別効果分析
月間平均アクティブ日数に基づきユーザーを3セグメントに分類（低利用 / 中利用 / 高利用）し、各健診指標の改善量を比較します。

- 高利用グループと低利用グループの改善量の差を**Mann-Whitney U検定**（ノンパラメトリック）で検定します。正規分布を前提としないため、健診値のような裾の重い分布にも適用しやすい手法です。
- セグメント × 指標の改善量平均をヒートマップで表示します。direction=decrease の指標（BMIなど値が下がると改善）は符号を反転して表示します。

### 4. 時系列・コホート分析
- コホート別（利用開始月）の月次継続率ヒートマップ
- 利用継続月数 × 平均健康スコア改善量の折れ線グラフ（エラーバー付き）

### 上級者向け：コードからの利用

`pipeline/analysis/propensity.py` に傾向スコアマッチングを実装しています。セレクションバイアスを補正した平均処置効果（ATE）を推定するためのもので、ダッシュボードUIには組み込んでいません。コマンドラインまたはNotebookから直接呼び出して利用できます。

```python
from pipeline.loader import DataLoader
from pipeline.preprocess import build_analysis_dataset
from pipeline.analysis.propensity import run_propensity_matching

loader = DataLoader()
dataset = build_analysis_dataset(loader)
result = run_propensity_matching(dataset)
print(f"ATE: {result.ate:.3f} ± {result.ate_se:.3f}（マッチングペア数: {result.n_matched}）")
```

---

## 技術スタック

| 技術 | 用途 | 選定理由 |
|---|---|---|
| Python 3.11 | 実装言語 | データ分析エコシステムが充実 |
| Streamlit | WebUI | Pythonのみでインタラクティブなダッシュボードを構築できる |
| pandas | データ操作 | 表形式データの操作に必要十分 |
| SQLite | データ永続化 | 外部サービス不要で起動のたびに再生成しない設計が実現できる |
| scipy | 統計検定 | Pearson / Spearman相関・Mann-Whitney U検定 |
| scikit-learn | 傾向スコア推定 | ロジスティック回帰・標準化 |
| plotly | 可視化 | インタラクティブなグラフ（散布図・ヒートマップ・折れ線）|
| PyYAML | config読み込み | `safe_load` のみを使用 |
| google-generativeai | AI解説（オプション） | Gemini APIによる分析結果の自然言語解説 |
| python-dotenv | 環境変数管理 | APIキーをコードに直書きしない |

---

## セットアップ

```bash
# 1. リポジトリをクローン
git clone <repository-url>
cd phr-analysis-tool

# 2. 仮想環境の作成・有効化
python -m venv .venv

# macOS / Linux
source .venv/bin/activate

# Windows
.venv\Scripts\activate

# 3. 依存パッケージのインストール
pip install -r requirements.txt

# 4. アプリの起動
streamlit run app.py
```

ブラウザで `http://localhost:8501` が開きます。サイドバーの「▶ 分析を実行」ボタンを押すと分析が開始されます。

> **データはSQLiteとして同梱済みです（`data/phr_dummy.db`）。**
> ダミーデータの再生成コマンドを実行する必要はありません。

### Gemini AI解説機能（任意）

```bash
cp .env.example .env
# .env を編集して GEMINI_API_KEY を設定
```

設定すると、各分析タブにAIによる自然言語解説が追加されます。

---

## データについて

### 概要

本ツールで使用しているデータは**実データではなく架空のダミーデータ**です。実際の企業・ユーザー・健診結果は一切含みません。

| 項目 | 内容 |
|---|---|
| ユーザー数 | 500人 |
| 観測期間 | 2023年1月〜2024年12月（24ヶ月） |
| 総レコード数 | 約653,789件 |
| 保存形式 | SQLite（`data/phr_dummy.db`） |

### スキーマ設計の方針

テーブルのカラム名・型はBigQuery `platform_analytics` の実スキーマを参考に設計しています。

| テーブル | 対応する実テーブル | 状態 |
|---|---|---|
| account_master | platform_analytics.account_master | 利用可能 |
| group_dimensions | platform_analytics.group_dimensions | 利用可能 |
| activity_metrics | platform_analytics.activity_metrics | 利用可能 |
| interaction_stream | platform_analytics.interaction_stream | 利用可能 |
| health_checkup | platform_analytics.health_checkup | BigQuery化予定 |

### ダミーデータに混入している「意図的な相関」について

ダミーデータには、**利用量が多いユーザーほど健診指標が改善しやすい傾向**を意図的に混入しています。これは「PHRアプリに実際に効果があるとした場合、どのような分析結果が得られるか」を再現するためです。完全な相関にはしておらず、実際のデータで見られるような個人差・ノイズを加えています（health_score改善量の標準偏差：約4点）。

本番環境では実データに置き換えることで、相関の有無・強度が変化する可能性があります。

### interaction_stream の event_category について

`event_category` の実値は現時点で確認中のため、ダミーデータでは `"visit"` を仮定値として使用しています。実値が判明した場合は `config/data_sources.yaml` の1行を変更するだけで対応できます。コードの修正は不要です。

```yaml
# config/data_sources.yaml
interaction_stream:
  aggregation:
    active_days:
      filter:
        event_category: "visit"  # ← 実値に変更するだけ
```

### health_checkup テーブルについて

健診結果テーブルは現在ダミーデータをSQLiteで管理していますが、BigQueryへのテーブル化が予定されています。移行時は `config/data_sources.yaml` の `source` 欄を変更するだけで対応できます。

---

## 将来の拡張（Phase2）

### データソースの差し替え（yamlを1行変えるだけ）

`config/data_sources.yaml` の `source` と接続先を変更するだけで、コードを一切変更せずにデータソースを切り替えられます。

**Step 1: yamlの source を変更する**

```yaml
# 変更前（SQLite）
health_checkup:
  source: sqlite
  db_path: data/phr_dummy.db

# 変更後（BigQuery）
health_checkup:
  source: bigquery
  table: platform_analytics.health_checkup
```

**Step 2: `_load_bigquery()` を実装する**（`pipeline/loader.py` にコメントアウトの実装例あり）

```python
def _load_bigquery(self, cfg: dict) -> pd.DataFrame:
    from google.cloud import bigquery
    client = bigquery.Client()
    return client.query(f"SELECT * FROM `{cfg['table']}`").to_dataframe()
```

これだけで移行が完了します。分析ロジックの修正は不要です。

### Phase2：セマンティックモデル + マルチエージェント

Phase1の分析関数（`correlation.py` 等）はすべて「DataFrameを受け取りDataFrameを返す」設計のため、Phase2のClaudeエージェントからそのまま呼び出せます。

```python
# Phase2 エージェントからの呼び出し例（コードは変更不要）
from pipeline.loader import DataLoader
from pipeline.preprocess import build_analysis_dataset
from pipeline.analysis import run_correlation, run_segmentation

loader = DataLoader()
dataset = build_analysis_dataset(loader)
corr = run_correlation(dataset)   # Phase1のコードをそのまま利用
seg  = run_segmentation(dataset)
```

Phase2では以下の拡張を予定しています。

- **セマンティックモデル**: 指標定義・集計ルールをYAMLから自然言語で検索・参照できるレイヤー
- **マルチエージェント**: 分析・解釈・レポート生成を担う複数のClaudeエージェントが連携し、分析の自動化を推進

---

## 注意事項

### 相関は因果ではありません

本ツールが算出する相関係数・p値・検定結果は、**変数間の統計的な関連性**を示すものであり、因果関係の証明ではありません。「アクティブ日数が増えると健康スコアが改善する」という表現は因果を含意するため、本ツールでは「〜との相関が見られました」「〜の傾向が示唆されます」という表現を使用しています。

### セレクションバイアスについて

アプリをより多く利用するユーザーは、もともと健康意識が高く、食事・運動・定期検診などの健康行動を積極的に取っている可能性があります。このような場合、アプリの利用量と健康指標の改善は相関しますが、その改善はアプリによるものではなく、元々の健康行動によるものかもしれません（セレクションバイアス）。この問題を緩和するためには、本ツールに実装している傾向スコアマッチングを用いて「利用量以外の条件が近いユーザー同士を比較する」アプローチが有効と考えられます。

### 本番環境での利用について

実データを用いた本番運用では、相関分析やセグメント比較だけでなく、`pipeline/analysis/propensity.py` の傾向スコアマッチングによるバイアス補正を必ず実施することを推奨します。セレクションバイアスが補正されていない分析結果のみに基づく意思決定は、効果の過大評価につながる可能性があります。また、健診結果は年1回のスナップショットであるため、季節変動やライフイベントの影響も解釈時に考慮してください。
