"""
セグメント別効果分析
- engagement_level（低/中/高）× 健診指標の改善量をMann-Whitney U検定で比較
- ヒートマップ用データ（セグメント × 指標の改善量平均）を返す
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd
from scipy import stats


@dataclass
class SegmentationResult:
    heatmap_df: pd.DataFrame       # 行=engagement_level, 列=指標, 値=改善量平均
    test_results: pd.DataFrame     # 指標ごとの検定結果（high vs low の Mann-Whitney U）
    segment_counts: pd.Series      # セグメントごとのサンプル数


HEALTH_METRICS = [
    "health_score", "bmi", "systolic_bp", "diastolic_bp",
    "blood_glucose", "hba1c", "hdl_cholesterol", "ldl_cholesterol",
    "triglycerides", "ast", "alt", "ggt", "egfr",
]

# direction=decrease の指標（値が下がると改善）
DECREASE_METRICS = {
    "bmi", "systolic_bp", "diastolic_bp", "blood_glucose", "hba1c",
    "ldl_cholesterol", "triglycerides", "ast", "alt", "ggt", "total_cholesterol",
}


def run_segmentation(dataset: pd.DataFrame) -> SegmentationResult:
    """
    Args:
        dataset: build_analysis_dataset() の戻り値
    Returns:
        SegmentationResult
    """
    df = dataset.copy()
    segment_order = ["low", "medium", "high"]

    # ヒートマップデータ（改善量の平均）
    available_metrics = [m for m in HEALTH_METRICS if f"delta_{m}" in df.columns]
    delta_cols = [f"delta_{m}" for m in available_metrics]

    heatmap_df = (
        df.groupby("engagement_level")[delta_cols]
        .mean()
        .reindex([s for s in segment_order if s in df["engagement_level"].unique()])
    )
    # direction=decrease の指標は符号を反転して「改善量（正値=改善）」に統一して表示
    # 列名変更の前に delta_ プレフィックス付き列名でアクセスする
    for m in available_metrics:
        if m in DECREASE_METRICS:
            heatmap_df[f"delta_{m}"] = -heatmap_df[f"delta_{m}"]

    # delta_ プレフィックスを除去（列名変更は符号反転の後に行う）
    heatmap_df.columns = available_metrics

    # Mann-Whitney U 検定 (high vs low)
    test_rows = []
    high_group = df[df["engagement_level"] == "high"]
    low_group = df[df["engagement_level"] == "low"]

    for m in available_metrics:
        col = f"delta_{m}"
        h = high_group[col].dropna()
        l = low_group[col].dropna()
        if len(h) < 5 or len(l) < 5:
            continue
        stat, p = stats.mannwhitneyu(h, l, alternative="two-sided")
        test_rows.append({
            "metric": m,
            "high_mean": round(h.mean(), 3),
            "low_mean": round(l.mean(), 3),
            "u_stat": round(stat, 1),
            "p_value": round(p, 4),
            "significant": p < 0.05,
            "n_high": len(h),
            "n_low": len(l),
        })

    test_results = pd.DataFrame(test_rows)
    segment_counts = df["engagement_level"].value_counts()

    return SegmentationResult(
        heatmap_df=heatmap_df,
        test_results=test_results,
        segment_counts=segment_counts,
    )
