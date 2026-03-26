"""
前処理モジュール — テーブル結合・欠損補完・分析用マスターデータの構築
"""

from __future__ import annotations

import pandas as pd
import yaml
from pathlib import Path

from pipeline.loader import DataLoader


def build_master(loader: DataLoader) -> pd.DataFrame:
    """
    account_master × group_dimensions を結合し、
    engagement_level（利用強度）を付与したマスター DataFrame を返す。
    """
    account = loader.load("account_master")
    group = loader.load("group_dimensions")

    # group_dimensions は group_id × unit_id の粒度なので group_id 単位でユニーク化
    group_unique = group.drop_duplicates(subset=["group_id"]).copy()

    master = account.merge(
        group_unique[["group_id", "entity_name", "region_name", "group_category"]],
        on="group_id",
        how="left",
        suffixes=("", "_grp"),
    )
    return master


def build_engagement(loader: DataLoader) -> pd.DataFrame:
    """
    月次アクティブ日数を集計し、ユーザーごとの平均 active_days と
    engagement_level（low / medium / high）を返す。
    """
    active_days = loader.load_aggregated("interaction_stream", "active_days")
    active_days.columns = ["account_id", "year_month", "active_days"]

    user_avg = (
        active_days.groupby("account_id")["active_days"]
        .mean()
        .reset_index()
        .rename(columns={"active_days": "avg_active_days"})
    )

    # engagement_level は metrics_definition.yaml の定義に従う
    metrics_path = Path("config/metrics_definition.yaml")
    with metrics_path.open(encoding="utf-8") as f:
        metrics_cfg = yaml.safe_load(f)

    segs = metrics_cfg["derived_metrics"]["engagement_level"]["segments"]
    # low: active_days < 5, medium: 5 <= active_days < 15, high: active_days >= 15

    def classify(avg: float) -> str:
        if avg < 5:
            return "low"
        elif avg < 15:
            return "medium"
        else:
            return "high"

    user_avg["engagement_level"] = user_avg["avg_active_days"].apply(classify)
    return user_avg


def build_steps(loader: DataLoader) -> pd.DataFrame:
    """月次合計歩数を集計して返す"""
    steps = loader.load_aggregated("activity_metrics", "monthly_steps")
    steps.columns = ["account_id", "year_month", "monthly_steps"]
    return steps


def build_checkup_diff(loader: DataLoader) -> pd.DataFrame:
    """
    健診結果の baseline / followup を横持ちに変換し、各指標の差分（改善量）を計算する。
    正値 = 改善（direction=decrease の指標は符号を反転）

    注意: baseline と followup の両方が存在する account_id のみを対象とする（inner join）。
    pandas の DataFrame 同士の引き算はインデックス自動アライメントにより、
    片方にしか存在しない account_id で NaN を増殖させるため、事前に inner merge する。
    """
    checkup = loader.load("health_checkup")

    numeric_cols = [
        "bmi", "systolic_bp", "diastolic_bp", "blood_glucose", "hba1c",
        "total_cholesterol", "hdl_cholesterol", "ldl_cholesterol",
        "triglycerides", "ast", "alt", "ggt", "egfr", "health_score",
    ]

    baseline = (
        checkup[checkup["period"] == "baseline"][["account_id"] + numeric_cols]
        .drop_duplicates(subset=["account_id"])
    )
    followup = (
        checkup[checkup["period"] == "followup"][["account_id"] + numeric_cols]
        .drop_duplicates(subset=["account_id"])
    )

    # inner join で両期存在するユーザーのみに絞る（index alignment バグを回避）
    merged = baseline.merge(followup, on="account_id", how="inner", suffixes=("_base", "_follow"))

    result = merged[["account_id"]].copy()
    for col in numeric_cols:
        result[f"base_{col}"] = merged[f"{col}_base"]
        result[f"delta_{col}"] = merged[f"{col}_follow"] - merged[f"{col}_base"]

    return result


def build_analysis_dataset(loader: DataLoader) -> pd.DataFrame:
    """
    全テーブルを結合した分析用マスターデータセットを返す。

    Returns:
        account_id, region_name, entity_name, group_category,
        engagement_level, avg_active_days,
        base_* (baseline 値), delta_* (改善量)
    """
    master = build_master(loader)
    engagement = build_engagement(loader)
    checkup_diff = build_checkup_diff(loader)

    dataset = (
        master[["account_id", "region_name", "entity_name", "group_category"]]
        .merge(engagement, on="account_id", how="inner")
        .merge(checkup_diff, on="account_id", how="inner")
    )
    return dataset
