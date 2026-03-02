from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Tuple

import numpy as np
import pandas as pd


@dataclass
class InternalMetrics:
    by_group: Dict[Tuple[str, str], Dict[str, float]]


class InternalAnalysisAgent:
    def run(self, df: pd.DataFrame) -> InternalMetrics:
        metrics: Dict[Tuple[str, str], Dict[str, float]] = {}
        grouped = df.sort_values("week").groupby(["district_county", "cigarette_type"])

        gross_profit = (df["actual_sales"] * df["gross_margin_rate"]).groupby([df["district_county"], df["cigarette_type"]]).sum()
        total_profit = gross_profit.sum() if gross_profit.sum() > 0 else 1.0

        for key, g in grouped:
            g = g.sort_values("week")
            recent4 = g.tail(4)
            recent6 = g.tail(6)
            recent12 = g.tail(12)

            avg_quota_4 = float(recent4["quota"].mean())
            avg_sales_4 = float(recent4["actual_sales"].mean())
            sell_through_4 = float((recent4["actual_sales"].sum() + 1e-6) / (recent4["quota"].sum() + 1e-6))

            if "inventory" in g.columns and not g["inventory"].isna().all():
                inventory_pressure = float((recent4["inventory"].mean() + 1e-6) / (avg_quota_4 + 1e-6))
            else:
                inventory_pressure = float(max(avg_quota_4 - avg_sales_4, 0.0) / (avg_quota_4 + 1e-6))

            if len(recent6) >= 2:
                x = np.arange(len(recent6))
                slope = np.polyfit(x, recent6["gross_margin_rate"].to_numpy(), 1)[0]
            else:
                slope = 0.0

            demand_volatility = float(recent12["actual_sales"].std(ddof=0) / (recent12["actual_sales"].mean() + 1e-6))
            profit_share = float(gross_profit.loc[key] / total_profit)

            metrics[key] = {
                "avg_quota_4": avg_quota_4,
                "avg_sales_4": avg_sales_4,
                "sell_through_4": sell_through_4,
                "inventory_pressure": inventory_pressure,
                "margin_trend_slope": float(slope),
                "demand_volatility": demand_volatility,
                "profit_share": profit_share,
                "history_weeks": float(len(g)),
            }

        return InternalMetrics(by_group=metrics)
