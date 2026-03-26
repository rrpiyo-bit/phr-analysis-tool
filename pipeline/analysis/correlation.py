"""
利用×健診 相関分析
- active_days 平均 × health_score 改善量の散布図データと相関係数・p値を返す
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd
from scipy import stats


@dataclass
class CorrelationResult:
    df: pd.DataFrame                    # 散布図用データ（account_id, avg_active_days, delta_health_score, engagement_level）
    r: float                            # Pearson 相関係数
    p_value: float                      # p 値（Pearson）
    rho: float                          # Spearman 順位相関係数（外れ値に頑健）
    rho_p_value: float                  # p 値（Spearman）
    n: int                              # サンプル数
    significant: bool                   # Pearson p < 0.05 か
    metric_results: list[dict] = field(default_factory=list)  # 全指標の相関まとめ


def run_correlation(dataset: pd.DataFrame) -> CorrelationResult:
    """
    Pearson と Spearman の両方を計算する。
    Pearson は線形性・正規性を前提とし外れ値の影響を受けやすい。
    Spearman は順位ベースのため外れ値に頑健で、非線形な単調関係も捉える。
    両者が大きく乖離する場合は外れ値または非線形性を疑うこと。

    Args:
        dataset: build_analysis_dataset() の戻り値
    Returns:
        CorrelationResult
    """
    df = dataset.dropna(subset=["avg_active_days", "delta_health_score"]).copy()

    r, p = stats.pearsonr(df["avg_active_days"], df["delta_health_score"])
    rho, rho_p = stats.spearmanr(df["avg_active_days"], df["delta_health_score"])

    # 全健診指標との相関をまとめる（Pearson + Spearman 両方）
    delta_cols = [c for c in df.columns if c.startswith("delta_")]
    metric_results = []
    for col in delta_cols:
        sub = df.dropna(subset=[col])
        if len(sub) < 10:
            continue
        r_i, p_i = stats.pearsonr(sub["avg_active_days"], sub[col])
        rho_i, rho_p_i = stats.spearmanr(sub["avg_active_days"], sub[col])
        metric_results.append({
            "metric": col.replace("delta_", ""),
            "r": round(r_i, 3),
            "p_value": round(p_i, 4),
            "rho": round(rho_i, 3),
            "rho_p_value": round(rho_p_i, 4),
            "significant": p_i < 0.05,
            "n": len(sub),
        })

    scatter_df = df[["account_id", "avg_active_days", "delta_health_score", "engagement_level"]].copy()

    return CorrelationResult(
        df=scatter_df,
        r=round(r, 3),
        p_value=round(p, 4),
        rho=round(rho, 3),
        rho_p_value=round(rho_p, 4),
        n=len(df),
        significant=p < 0.05,
        metric_results=metric_results,
    )
