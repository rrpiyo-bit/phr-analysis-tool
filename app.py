"""
PHRアプリ効果分析ダッシュボード — Streamlit エントリポイント
"""

from __future__ import annotations

import io
import os
import warnings
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
import yaml
from dotenv import load_dotenv

warnings.filterwarnings("ignore")
load_dotenv()

# ---- ページ設定 ----------------------------------------------------------------
st.set_page_config(
    page_title="PHR 効果分析ダッシュボード",
    page_icon="🏥",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ---- スタイル ------------------------------------------------------------------
st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Noto+Sans+JP:wght@400;500;700&family=DM+Mono&display=swap');

    html, body, [class*="css"] {
        font-family: 'Noto Sans JP', sans-serif;
    }
    code, pre, .stCode {
        font-family: 'DM Mono', monospace !important;
    }
    .metric-card {
        background: #F0F9FF;
        border: 1px solid #BAE6FD;
        border-radius: 12px;
        padding: 16px 20px;
        text-align: center;
    }
    .metric-card .value {
        font-size: 2rem;
        font-weight: 700;
        color: #0EA5E9;
    }
    .metric-card .label {
        font-size: 0.85rem;
        color: #64748B;
        margin-top: 4px;
    }
    .warning-box {
        background: #FFF7ED;
        border-left: 4px solid #F97316;
        padding: 12px 16px;
        border-radius: 0 8px 8px 0;
        font-size: 0.9rem;
        color: #7C3AED;
    }
    h1, h2, h3 {
        color: #0C4A6E;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# ---- ヘルパー -----------------------------------------------------------------

def get_causality_warning() -> str:
    try:
        with open("config/metrics_definition.yaml", encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
        return cfg["analysis_rules"]["causality_warning"]
    except Exception:
        return "相関分析の結果は因果関係を示すものではありません。"


def load_pipeline(data_dir: Path):
    """パイプラインを初期化してデータセットを返す"""
    import sys
    sys.path.insert(0, str(Path(__file__).parent))

    from pipeline.loader import DataLoader
    from pipeline.preprocess import build_analysis_dataset, build_engagement, build_steps

    loader = DataLoader("config/data_sources.yaml")
    dataset = build_analysis_dataset(loader)
    return loader, dataset


@st.cache_data(show_spinner=False)
def cached_load():
    return load_pipeline(Path("data"))


# ---- サイドバー ---------------------------------------------------------------

with st.sidebar:
    st.markdown("## ⚙️ 設定")
    st.markdown("---")

    use_sample = st.radio(
        "データソース",
        ["サンプルデータを使用", "CSVをアップロード"],
        index=0,
    )

    uploaded_files = {}
    if use_sample == "CSVをアップロード":
        st.markdown("**5テーブルをアップロード**")
        for tbl in ["account_master", "group_dimensions", "activity_metrics",
                    "interaction_stream", "health_checkup"]:
            f = st.file_uploader(f"{tbl}.csv", type="csv", key=f"upload_{tbl}")
            if f:
                uploaded_files[tbl] = f

    st.markdown("---")
    gemini_key = st.text_input(
        "GEMINI_API_KEY（任意）",
        value=os.getenv("GEMINI_API_KEY", ""),
        type="password",
        help="入力すると各分析にAI解説が追加されます",
    )
    use_llm = bool(gemini_key)

    st.markdown("---")
    st.markdown("**分析対象期間**")
    period_start = st.selectbox("開始", ["2023-01", "2023-04", "2023-07", "2024-01"], index=0)
    period_end = st.selectbox("終了", ["2024-12", "2024-09", "2024-06", "2024-03"], index=0)

    st.markdown("---")
    run_btn = st.button("▶ 分析を実行", type="primary", use_container_width=True)


# ---- メインコンテンツ ---------------------------------------------------------

st.markdown("# 🏥 PHRアプリ 効果分析ダッシュボード")
st.markdown(
    "PHRアプリの利用ログと健診結果を掛け合わせ、**アプリ利用が健康指標の改善に寄与しているか**を分析します。"
)

# データ読み込み
if not run_btn and "dataset" not in st.session_state:
    st.info("サイドバーの「▶ 分析を実行」ボタンを押してください。")
    st.stop()

if run_btn or "dataset" not in st.session_state:
    with st.spinner("データを読み込んでいます..."):
        try:
            if use_sample == "サンプルデータを使用":
                db_path = Path("data/phr_dummy.db")
                if not db_path.exists():
                    st.error(
                        "データベースが見つかりません: data/phr_dummy.db\n\n"
                        "`python data/generate_dummy.py` を実行してDBを生成してください。"
                    )
                    st.stop()

                loader, dataset = cached_load()
            else:
                # アップロードされた CSV を一時的に使用
                if len(uploaded_files) < 5:
                    st.error("5テーブルすべてのCSVをアップロードしてください。")
                    st.stop()
                import sys, tempfile
                sys.path.insert(0, str(Path(__file__).parent))
                from pipeline.loader import DataLoader
                from pipeline.preprocess import build_analysis_dataset

                # 一時ディレクトリに CSV を書き出し、その場所を指す一時 config を生成する。
                # DataLoader は config のパスを基準にファイルを探すため、
                # オリジナルの data_sources.yaml を書き換えずに一時 config 経由でロードする。
                tmp_dir = Path(tempfile.mkdtemp(prefix="phr_upload_"))
                for tbl, f in uploaded_files.items():
                    csv_bytes = f.read()
                    if not csv_bytes:
                        st.error(f"{tbl}.csv が空です。")
                        st.stop()
                    (tmp_dir / f"{tbl}.csv").write_bytes(csv_bytes)

                # オリジナル config を読み込んでパスだけ差し替え
                import yaml
                with open("config/data_sources.yaml", encoding="utf-8") as cfg_f:
                    tmp_cfg = yaml.safe_load(cfg_f)
                for tbl in uploaded_files:
                    tmp_cfg["tables"][tbl]["source"] = "csv"
                    tmp_cfg["tables"][tbl]["path"] = str(tmp_dir / f"{tbl}.csv")
                tmp_cfg_path = tmp_dir / "data_sources.yaml"
                with open(tmp_cfg_path, "w", encoding="utf-8") as cfg_f:
                    yaml.dump(tmp_cfg, cfg_f, allow_unicode=True)

                loader = DataLoader(str(tmp_cfg_path))
                dataset = build_analysis_dataset(loader)

            st.session_state["loader"] = loader
            st.session_state["dataset"] = dataset
        except FileNotFoundError as e:
            st.error(f"データファイルが見つかりません: {e}")
            st.stop()
        except Exception as e:
            st.error(f"データ読み込みエラー: {e}")
            st.stop()

loader: object = st.session_state["loader"]
dataset: pd.DataFrame = st.session_state["dataset"]

# ---- タブ -------------------------------------------------------------------

tab_overview, tab_corr, tab_seg, tab_trend = st.tabs([
    "📊 概要",
    "🔗 利用×健診 相関",
    "🧩 セグメント別分析",
    "📈 時系列・コホート",
])

# ===========================================================================
# タブ1: 概要
# ===========================================================================
with tab_overview:
    st.markdown("## 概要")

    n_users = len(dataset)
    improved = (dataset["delta_health_score"] > 0).sum()
    improvement_rate = improved / n_users * 100

    from pipeline.analysis.correlation import run_correlation
    corr_result = run_correlation(dataset)
    n_significant = sum(1 for m in corr_result.metric_results if m["significant"])

    # KPI カード
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.markdown(
            f'<div class="metric-card"><div class="value">{n_users:,}</div>'
            f'<div class="label">分析対象ユーザー数</div></div>',
            unsafe_allow_html=True,
        )
    with col2:
        st.markdown(
            f'<div class="metric-card"><div class="value">{improvement_rate:.1f}%</div>'
            f'<div class="label">健康スコア改善率</div></div>',
            unsafe_allow_html=True,
        )
    with col3:
        seg_counts = dataset["engagement_level"].value_counts()
        high_pct = seg_counts.get("high", 0) / n_users * 100
        st.markdown(
            f'<div class="metric-card"><div class="value">{high_pct:.1f}%</div>'
            f'<div class="label">高利用ユーザー比率</div></div>',
            unsafe_allow_html=True,
        )
    with col4:
        st.markdown(
            f'<div class="metric-card"><div class="value">{n_significant}</div>'
            f'<div class="label">有意な相関を示した指標数</div></div>',
            unsafe_allow_html=True,
        )

    st.markdown("---")

    # データ品質確認
    st.markdown("### データ品質確認")
    col_a, col_b = st.columns(2)

    with col_a:
        st.markdown("**セグメント分布**")
        seg_df = dataset["engagement_level"].value_counts().reset_index()
        seg_df.columns = ["利用強度", "人数"]
        seg_df["割合(%)"] = (seg_df["人数"] / n_users * 100).round(1)
        st.dataframe(seg_df, use_container_width=True, hide_index=True)

    with col_b:
        st.markdown("**健康スコア改善量の分布**")
        fig = px.histogram(
            dataset,
            x="delta_health_score",
            nbins=40,
            color="engagement_level",
            color_discrete_map={"low": "#94A3B8", "medium": "#38BDF8", "high": "#0EA5E9"},
            title="health_score 改善量（followup − baseline）",
            labels={"delta_health_score": "改善量（点）", "engagement_level": "利用強度"},
        )
        fig.update_layout(height=300, margin=dict(t=40, b=0))
        st.plotly_chart(fig, use_container_width=True)

    st.markdown("---")
    st.markdown("**欠損値チェック**")
    delta_cols = [c for c in dataset.columns if c.startswith("delta_")]
    missing = dataset[delta_cols].isnull().sum()
    missing_df = missing[missing > 0].reset_index()
    if len(missing_df) == 0:
        st.success("欠損値なし")
    else:
        missing_df.columns = ["カラム", "欠損数"]
        st.dataframe(missing_df, use_container_width=True, hide_index=True)


# ===========================================================================
# タブ2: 利用×健診 相関
# ===========================================================================
with tab_corr:
    st.markdown("## 利用×健診 相関分析")

    from pipeline.analysis.correlation import run_correlation
    corr = run_correlation(dataset)

    # 警告
    st.markdown(
        f'<div class="warning-box">⚠️ {get_causality_warning()}</div>',
        unsafe_allow_html=True,
    )
    st.markdown("")

    # 主要指標（health_score）の散布図
    col_l, col_r = st.columns([2, 1])
    with col_l:
        fig = px.scatter(
            corr.df,
            x="avg_active_days",
            y="delta_health_score",
            color="engagement_level",
            color_discrete_map={"low": "#94A3B8", "medium": "#38BDF8", "high": "#0EA5E9"},
            trendline="ols",
            trendline_scope="overall",
            trendline_color_override="#EF4444",
            labels={
                "avg_active_days": "月間平均アクティブ日数",
                "delta_health_score": "健康スコア改善量（点）",
                "engagement_level": "利用強度",
            },
            title="アプリ利用日数 × 健康スコア改善量",
        )
        fig.update_layout(height=450)
        st.plotly_chart(fig, use_container_width=True)

    with col_r:
        st.markdown("### 相関係数")
        sign = "✅" if corr.significant else "—"
        st.markdown(
            f'<div class="metric-card">'
            f'<div class="value">r = {corr.r}</div>'
            f'<div class="label">p値 = {corr.p_value} {sign}</div>'
            f'<div class="label">n = {corr.n}</div>'
            f'</div>',
            unsafe_allow_html=True,
        )
        st.markdown("")
        if corr.significant:
            st.success("p < 0.05 で有意な相関があります")
        else:
            st.info("有意な相関は認められませんでした")

    # 全指標の相関まとめ
    st.markdown("---")
    st.markdown("### 全健診指標との相関")
    if corr.metric_results:
        metric_df = pd.DataFrame(corr.metric_results)
        metric_df = metric_df.sort_values("p_value")
        metric_df["有意"] = metric_df["significant"].map({True: "✅", False: ""})
        st.dataframe(
            metric_df[["metric", "r", "p_value", "有意", "n"]].rename(columns={
                "metric": "指標", "r": "相関係数", "p_value": "p値", "n": "サンプル数"
            }),
            use_container_width=True,
            hide_index=True,
        )

    # LLM 解説
    if use_llm:
        with st.expander("🤖 AI解説（Gemini）"):
            try:
                import google.generativeai as genai
                genai.configure(api_key=gemini_key)
                model = genai.GenerativeModel("gemini-1.5-flash")
                prompt = (
                    f"PHRアプリの利用日数と健康スコア改善量の相関係数は r={corr.r}、"
                    f"p値={corr.p_value}でした。この結果を医療・ヘルスケアの観点から"
                    f"200字以内で平易に解説してください。因果関係の断定は避けてください。"
                )
                response = model.generate_content(prompt)
                st.markdown(response.text)
            except Exception as e:
                st.error(f"AI解説の取得に失敗しました: {e}")


# ===========================================================================
# タブ3: セグメント別分析
# ===========================================================================
with tab_seg:
    st.markdown("## セグメント別効果分析")

    from pipeline.analysis.segmentation import run_segmentation
    seg = run_segmentation(dataset)

    # ヒートマップ
    st.markdown("### 利用強度 × 健診指標の改善量ヒートマップ")
    st.caption("値は「改善量」の平均。direction=decrease の指標は符号を反転して表示（正値=改善）")

    heatmap_data = seg.heatmap_df
    if len(heatmap_data) > 0:
        fig = go.Figure(
            data=go.Heatmap(
                z=heatmap_data.values,
                x=heatmap_data.columns.tolist(),
                y=heatmap_data.index.tolist(),
                colorscale="RdYlGn",
                zmid=0,
                text=heatmap_data.round(2).values,
                texttemplate="%{text}",
                hovertemplate="利用強度: %{y}<br>指標: %{x}<br>改善量平均: %{z:.3f}<extra></extra>",
            )
        )
        fig.update_layout(
            height=300,
            xaxis_title="健診指標",
            yaxis_title="利用強度",
            margin=dict(t=20, b=40),
        )
        st.plotly_chart(fig, use_container_width=True)

    st.markdown("---")

    # 検定結果
    st.markdown("### Mann-Whitney U検定（high vs low）")
    st.caption("高利用グループと低利用グループの改善量に差があるかを検定")
    if len(seg.test_results) > 0:
        display_df = seg.test_results.copy()
        display_df["有意"] = display_df["significant"].map({True: "✅ p<0.05", False: ""})
        st.dataframe(
            display_df[["metric", "high_mean", "low_mean", "p_value", "有意", "n_high", "n_low"]].rename(
                columns={
                    "metric": "指標",
                    "high_mean": "高利用 平均改善量",
                    "low_mean": "低利用 平均改善量",
                    "p_value": "p値",
                    "n_high": "高利用 n",
                    "n_low": "低利用 n",
                }
            ),
            use_container_width=True,
            hide_index=True,
        )

    st.markdown("---")

    # セグメント別 health_score 改善量 箱ひげ図
    st.markdown("### 利用強度別 健康スコア改善量")
    segment_order = ["low", "medium", "high"]
    plot_df = dataset[dataset["engagement_level"].isin(segment_order)].copy()
    fig = px.box(
        plot_df,
        x="engagement_level",
        y="delta_health_score",
        color="engagement_level",
        category_orders={"engagement_level": segment_order},
        color_discrete_map={"low": "#94A3B8", "medium": "#38BDF8", "high": "#0EA5E9"},
        labels={
            "engagement_level": "利用強度",
            "delta_health_score": "健康スコア改善量（点）",
        },
        title="利用強度グループ別 健康スコア改善量分布",
    )
    fig.update_layout(height=400, showlegend=False)
    st.plotly_chart(fig, use_container_width=True)

    st.markdown(
        f'<div class="warning-box">⚠️ {get_causality_warning()}</div>',
        unsafe_allow_html=True,
    )


# ===========================================================================
# タブ4: 時系列・コホート
# ===========================================================================
with tab_trend:
    st.markdown("## 時系列・コホート分析")

    from pipeline.analysis.trend import run_trend
    trend = run_trend(loader, dataset)

    # コホート継続率ヒートマップ
    st.markdown("### コホート別 月次継続率（%）")
    st.caption("行: 利用開始月（コホート）、列: 経過月数、値: アクティブユーザー残存率")

    if len(trend.retention_df) > 0:
        ret_df = trend.retention_df.fillna(0)
        # 最大24コホートを表示
        display_ret = ret_df.tail(24)

        fig = go.Figure(
            data=go.Heatmap(
                z=display_ret.values,
                x=[f"M+{c}" for c in display_ret.columns],
                y=display_ret.index.tolist(),
                colorscale="Blues",
                zmin=0,
                zmax=100,
                text=display_ret.round(0).astype(int).values,
                texttemplate="%{text}%",
                hovertemplate="コホート: %{y}<br>経過: %{x}<br>継続率: %{z:.1f}%<extra></extra>",
            )
        )
        fig.update_layout(
            height=max(300, len(display_ret) * 22),
            xaxis_title="経過月数",
            yaxis_title="利用開始月",
            margin=dict(t=10, b=40),
        )
        st.plotly_chart(fig, use_container_width=True)

    st.markdown("---")

    # 利用継続月数 × 健康スコア改善量
    st.markdown("### 利用継続月数 × 平均健康スコア改善量")
    if len(trend.duration_score_df) > 0:
        dur_df = trend.duration_score_df

        fig = go.Figure()
        fig.add_trace(
            go.Scatter(
                x=dur_df["active_months"],
                y=dur_df["avg_improvement"],
                mode="lines+markers",
                name="平均改善量",
                line=dict(color="#0EA5E9", width=2),
                marker=dict(size=6),
                error_y=dict(
                    type="data",
                    array=dur_df["std_improvement"],
                    visible=True,
                    color="#BAE6FD",
                ),
            )
        )
        fig.add_hline(y=0, line_dash="dash", line_color="#94A3B8")
        fig.update_layout(
            height=380,
            xaxis_title="利用継続月数",
            yaxis_title="健康スコア平均改善量（点）",
            showlegend=False,
        )
        st.plotly_chart(fig, use_container_width=True)

        # テーブルも表示
        with st.expander("データ詳細"):
            st.dataframe(
                dur_df.rename(columns={
                    "active_months": "利用継続月数",
                    "avg_improvement": "平均改善量",
                    "n_users": "ユーザー数",
                    "std_improvement": "標準偏差",
                }),
                use_container_width=True,
                hide_index=True,
            )

    st.markdown(
        f'<div class="warning-box">⚠️ {get_causality_warning()}</div>',
        unsafe_allow_html=True,
    )
