"""
アダプター層 — CSV / BigQuery の差異を吸収し、常に pandas DataFrame を返す。
分析ロジックはこのファイルの存在を知らない。DataFrameしか見ない。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
import yaml


class DataLoader:
    def __init__(self, config_path: str = "config/data_sources.yaml"):
        config_file = Path(config_path)
        with config_file.open(encoding="utf-8") as f:
            self.config: dict[str, Any] = yaml.safe_load(f)
        self._base_dir = config_file.parent.parent  # プロジェクトルート

    # ------------------------------------------------------------------
    # 公開インターフェース
    # ------------------------------------------------------------------

    def load(self, table_name: str) -> pd.DataFrame:
        """テーブル名を渡すと設定に従い DataFrame を返す"""
        cfg = self._table_cfg(table_name)
        if cfg["source"] == "csv":
            return self._load_csv(cfg)
        elif cfg["source"] == "sqlite":
            return self._load_sqlite(cfg, table_name)
        elif cfg["source"] == "bigquery":
            return self._load_bigquery(cfg)
        else:
            raise ValueError(f"未対応の source: {cfg['source']}")

    def load_aggregated(self, table_name: str, metric_name: str) -> pd.DataFrame:
        """集計ルールに従い月次集計済み DataFrame を返す"""
        df = self.load(table_name)
        agg_cfg = self._table_cfg(table_name)["aggregation"][metric_name]
        return self._aggregate(df, agg_cfg, table_name)

    def available_tables(self) -> list[str]:
        return list(self.config["tables"].keys())

    # ------------------------------------------------------------------
    # 内部実装
    # ------------------------------------------------------------------

    def _table_cfg(self, table_name: str) -> dict:
        tables = self.config.get("tables", {})
        if table_name not in tables:
            raise KeyError(f"テーブル '{table_name}' が data_sources.yaml に定義されていません")
        return tables[table_name]

    def _load_csv(self, cfg: dict) -> pd.DataFrame:
        path = self._base_dir / cfg["path"]
        if not path.exists():
            raise FileNotFoundError(
                f"CSV ファイルが見つかりません: {path}\n"
                "data/generate_dummy.py を実行してダミーデータを生成してください。"
            )
        df = pd.read_csv(path, low_memory=False)

        # 日付カラムを datetime に変換
        date_col = cfg.get("date_column")
        if date_col and date_col in df.columns:
            df[date_col] = pd.to_datetime(df[date_col])

        return df

    def _load_sqlite(self, cfg: dict, table_name: str) -> pd.DataFrame:
        import sqlite3
        db_path = self._base_dir / cfg["db_path"]
        if not db_path.exists():
            raise FileNotFoundError(
                f"SQLite DB が見つかりません: {db_path}\n"
                "data/generate_dummy.py を実行してDBを生成してください。"
            )
        with sqlite3.connect(db_path) as conn:
            df = pd.read_sql_query(f"SELECT * FROM {table_name}", conn)

        # 日付カラムを datetime に変換
        date_col = cfg.get("date_column")
        if date_col and date_col in df.columns:
            df[date_col] = pd.to_datetime(df[date_col])

        return df

    def _load_bigquery(self, cfg: dict) -> pd.DataFrame:
        # BigQuery 移行時はここだけ実装すればよい
        # from google.cloud import bigquery
        # client = bigquery.Client()
        # table = cfg.get("table", cfg.get("path", "").replace("/", "."))
        # return client.query(f"SELECT * FROM `{table}`").to_dataframe()
        raise NotImplementedError(
            "BigQuery 接続は実データ移行時に実装します。\n"
            "config/data_sources.yaml の source を 'csv' のままにしておくか、"
            "_load_bigquery を実装してください。"
        )

    def _aggregate(self, df: pd.DataFrame, agg_cfg: dict, table_name: str) -> pd.DataFrame:
        """フィルタ → year_month 付与 → group_by → 集計 の順に処理"""
        df = df.copy()

        # フィルタ適用
        filters = agg_cfg.get("filter", {})
        for col, val in filters.items():
            if col in df.columns:
                df = df[df[col] == val]

        # year_month カラムを付与（group_by に含まれる場合）
        group_by: list[str] = agg_cfg.get("group_by", [])
        if "year_month" in group_by:
            date_col = self._table_cfg(table_name).get("date_column")
            if date_col and date_col in df.columns:
                df["year_month"] = pd.to_datetime(df[date_col]).dt.to_period("M").astype(str)

        # 集計
        target_col: str = agg_cfg["column"]
        calc: str = agg_cfg["calc"]

        available_group_by = [c for c in group_by if c in df.columns]

        if calc == "sum":
            result = df.groupby(available_group_by)[target_col].sum().reset_index()
        elif calc == "count_distinct":
            result = df.groupby(available_group_by)[target_col].nunique().reset_index()
        elif calc == "mean":
            result = df.groupby(available_group_by)[target_col].mean().reset_index()
        elif calc == "count":
            result = df.groupby(available_group_by)[target_col].count().reset_index()
        else:
            raise ValueError(f"未対応の集計方法: {calc}")

        result = result.rename(columns={target_col: agg_cfg.get("label", target_col)})
        return result
