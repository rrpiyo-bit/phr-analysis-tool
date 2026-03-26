"""
傾向スコアマッチング（Phase 1 後半）
セレクションバイアスを補正した効果推定
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler


@dataclass
class PropensityResult:
    matched_df: pd.DataFrame        # マッチング済みデータ
    ate: float                      # Average Treatment Effect（平均処置効果）
    ate_se: float                   # 標準誤差
    n_treated: int
    n_control: int
    n_matched: int


def run_propensity_matching(
    dataset: pd.DataFrame,
    treatment_col: str = "engagement_level",
    outcome_col: str = "delta_health_score",
    covariates: list[str] | None = None,
) -> PropensityResult:
    """
    高利用（high）vs 低利用（low）の傾向スコアマッチング。
    medium ユーザーは除外して二値比較を行う。

    Args:
        dataset: build_analysis_dataset() の戻り値
        treatment_col: 処置変数カラム名（engagement_level）
        outcome_col: アウトカムカラム名
        covariates: 傾向スコア推定に使う共変量
    Returns:
        PropensityResult
    """
    if covariates is None:
        covariates = [c for c in dataset.columns if c.startswith("base_")]

    df = dataset[dataset[treatment_col].isin(["high", "low"])].copy()
    df = df.dropna(subset=covariates + [outcome_col])

    if len(df) < 20:
        raise ValueError("傾向スコアマッチングに必要なサンプル数が不足しています（最低20件必要）")

    df["treatment"] = (df[treatment_col] == "high").astype(int)

    X = df[covariates].values
    y = df["treatment"].values

    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X)

    lr = LogisticRegression(max_iter=1000, random_state=42)
    lr.fit(X_scaled, y)
    df["propensity_score"] = lr.predict_proba(X_scaled)[:, 1]

    # 最近傍マッチング（1:1、キャリパー付き）
    # treated を propensity_score 昇順にソートして iteration 順序を固定する。
    # greedy matching はイテレーション順に依存するため、ソートにより再現性を担保する。
    treated = df[df["treatment"] == 1].copy().sort_values("propensity_score").reset_index(drop=True)
    control = df[df["treatment"] == 0].copy()

    caliper = 0.2 * df["propensity_score"].std()
    matched_pairs: list[tuple[int, int]] = []  # (treated_iloc, control_index)
    used_control: set[int] = set()

    for t_iloc, t_row in treated.iterrows():
        t_ps = t_row["propensity_score"]
        candidates = control[~control.index.isin(used_control)].copy()
        if len(candidates) == 0:
            break
        candidates["ps_diff"] = (candidates["propensity_score"] - t_ps).abs()
        best_idx = candidates["ps_diff"].idxmin()
        if candidates.loc[best_idx, "ps_diff"] <= caliper:
            matched_pairs.append((t_iloc, best_idx))
            used_control.add(best_idx)

    n_matched = len(matched_pairs)
    if n_matched == 0:
        raise ValueError("マッチングペアが見つかりませんでした。キャリパーを広げるか、共変量を確認してください。")

    treated_ilocs = [p[0] for p in matched_pairs]
    control_idxs = [p[1] for p in matched_pairs]

    matched_treated = treated.iloc[treated_ilocs]
    matched_control = control.loc[control_idxs]

    matched_df = pd.concat([matched_treated, matched_control])

    # ATE 計算（ペアの差分の平均）
    t_outcomes = matched_treated[outcome_col].values
    c_outcomes = matched_control[outcome_col].values
    ate = float(np.mean(t_outcomes - c_outcomes))
    ate_se = float(np.std(t_outcomes - c_outcomes, ddof=1) / np.sqrt(n_matched))

    return PropensityResult(
        matched_df=matched_df,
        ate=round(ate, 3),
        ate_se=round(ate_se, 3),
        n_treated=len(treated),
        n_control=len(control),
        n_matched=n_matched,
    )
