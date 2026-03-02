from __future__ import annotations

from dataclasses import dataclass
from typing import List

import pandas as pd


REQUIRED_COLUMNS = [
    "week",
    "district_county",
    "cigarette_type",
    "quota",
    "actual_sales",
    "gross_margin_rate",
]

OPTIONAL_NUMERIC_COLUMNS = [
    "inventory",
    "retail_price",
    "wholesale_price",
    "retailer_order_index",
    "policy_index",
    "competitor_index",
]


@dataclass
class DataValidationResult:
    dataframe: pd.DataFrame
    assumptions: List[str]


class DataValidationAgent:
    def run(self, raw_df: pd.DataFrame) -> DataValidationResult:
        missing = [c for c in REQUIRED_COLUMNS if c not in raw_df.columns]
        if missing:
            raise ValueError(f"缺少必要字段: {missing}")

        df = raw_df.copy()
        assumptions: List[str] = []

        if "city" not in df.columns:
            df["city"] = "未知地市"
            assumptions.append("输入未提供 city 字段，已默认填充为“未知地市”。")

        numeric_cols = ["week", "quota", "actual_sales", "gross_margin_rate"] + OPTIONAL_NUMERIC_COLUMNS
        for col in numeric_cols:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce")

        df = df.dropna(subset=["week", "district_county", "cigarette_type", "quota", "actual_sales", "gross_margin_rate"])
        df = df[df["quota"] >= 0]
        df = df[df["actual_sales"] >= 0]
        df = df[df["gross_margin_rate"].between(0, 1)]

        if df.empty:
            raise ValueError("数据清洗后为空，请检查输入内容和字段格式。")

        group_sizes = df.groupby(["district_county", "cigarette_type"]).size()
        small_groups = int((group_sizes < 12).sum())
        if small_groups > 0:
            assumptions.append(f"存在 {small_groups} 个区县-品规组合历史周数少于 12 周，预测置信度将下调。")

        if "retailer_order_index" not in df.columns or df["retailer_order_index"].isna().all():
            assumptions.append("未提供 retailer_order_index，已使用动销率作为替代需求指标。")

        if "retail_price" not in df.columns or "wholesale_price" not in df.columns:
            assumptions.append("未提供完整终端/批发价格，价格倒挂判断将弱化。")

        if "policy_index" not in df.columns:
            assumptions.append("未提供 policy_index，外部政策扰动按中性处理。")
        if "competitor_index" not in df.columns:
            assumptions.append("未提供 competitor_index，竞品冲击按中性处理。")

        df["week"] = df["week"].astype(int)
        return DataValidationResult(dataframe=df, assumptions=assumptions)
