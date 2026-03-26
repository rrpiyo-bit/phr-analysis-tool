"""
時系列・コホート分析
- コホート別（利用開始月）の月次継続率ヒートマップ
- 利用継続月数 × 健康スコア改善量の折れ線グラフ
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from pipeline.loader import DataLoader


@dataclass
class TrendResult:
    retention_df: pd.DataFrame      # コホート継続率（行=コホート月, 列=経過月数）
    duration_score_df: pd.DataFrame # 利用継続月数 × 平均health_score改善量


def run_trend(loader: DataLoader, dataset: pd.DataFrame) -> TrendResult:
    """
    Args:
        loader: DataLoader インスタンス
        dataset: build_analysis_dataset() の戻り値
    Returns:
        TrendResult
    """
    active_days_monthly = loader.load_aggregated("interaction_stream", "active_days")
    active_days_monthly.columns = ["account_id", "year_month", "active_days"]

    # --- コホート継続率ヒートマップ ---
    active_days_monthly["year_month"] = active_days_monthly["year_month"].astype(str)
    active_monthly = active_days_monthly[active_days_monthly["active_days"] >= 1].copy()

    # 各ユーザーの初回アクティブ月 = コホート月
    first_active = (
        active_monthly.groupby("account_id")["year_month"]
        .min()
        .reset_index()
        .rename(columns={"year_month": "cohort_month"})
    )
    active_monthly = active_monthly.merge(first_active, on="account_id")

    # 経過月数を計算
    active_monthly["cohort_month_dt"] = pd.to_datetime(active_monthly["cohort_month"])
    active_monthly["year_month_dt"] = pd.to_datetime(active_monthly["year_month"])
    active_monthly["months_since_start"] = (
        (active_monthly["year_month_dt"].dt.year - active_monthly["cohort_month_dt"].dt.year) * 12
        + (active_monthly["year_month_dt"].dt.month - active_monthly["cohort_month_dt"].dt.month)
    )

    # コホートサイズ
    cohort_sizes = first_active.groupby("cohort_month")["account_id"].nunique()

    # 各コホート・経過月数でのアクティブユーザー数
    retention_counts = (
        active_monthly.groupby(["cohort_month", "months_since_start"])["account_id"]
        .nunique()
        .reset_index()
    )
    retention_counts = retention_counts.merge(
        cohort_sizes.rename("cohort_size").reset_index(), on="cohort_month"
    )
    retention_counts["retention_rate"] = (
        retention_counts["account_id"] / retention_counts["cohort_size"] * 100
    )

    retention_df = retention_counts.pivot(
        index="cohort_month",
        columns="months_since_start",
        values="retention_rate",
    ).round(1)

    # 上位24ヶ月分のみ表示
    max_months = min(24, retention_df.columns.max() + 1 if len(retention_df.columns) > 0 else 24)
    retention_df = retention_df[[c for c in range(max_months) if c in retention_df.columns]]

    # --- 利用継続月数 × health_score 改善量 ---
    # 各ユーザーの利用継続月数（アクティブだった月の数）
    active_months_count = (
        active_monthly.groupby("account_id")["year_month"]
        .nunique()
        .reset_index()
        .rename(columns={"year_month": "active_months"})
    )

    duration_score = dataset[["account_id", "delta_health_score"]].merge(
        active_months_count, on="account_id", how="inner"
    )
    duration_score = duration_score.dropna(subset=["delta_health_score", "active_months"])

    duration_score_df = (
        duration_score.groupby("active_months")["delta_health_score"]
        .agg(["mean", "count", "std"])
        .reset_index()
        .rename(columns={"mean": "avg_improvement", "count": "n_users", "std": "std_improvement"})
    )
    duration_score_df["avg_improvement"] = duration_score_df["avg_improvement"].round(2)
    duration_score_df["std_improvement"] = duration_score_df["std_improvement"].round(2)

    return TrendResult(
        retention_df=retention_df,
        duration_score_df=duration_score_df,
    )
