from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Tuple

import pandas as pd


@dataclass
class ExternalMetrics:
    by_group: Dict[Tuple[str, str], Dict[str, float]]


class ExternalAnalysisAgent:
    def run(self, df: pd.DataFrame) -> ExternalMetrics:
        metrics: Dict[Tuple[str, str], Dict[str, float]] = {}
        grouped = df.sort_values("week").groupby(["district_county", "cigarette_type"])

        for key, g in grouped:
            g = g.sort_values("week")
            recent4 = g.tail(4)
            prev4 = g.tail(8).head(4)

            avg_recent = float(recent4["actual_sales"].mean())
            avg_prev = float(prev4["actual_sales"].mean()) if len(prev4) > 0 else avg_recent
            demand_momentum = (avg_recent - avg_prev) / (avg_prev + 1e-6)

            if "retail_price" in g.columns and "wholesale_price" in g.columns:
                mask = g["retail_price"].notna() & g["wholesale_price"].notna()
                valid = g[mask].tail(12)
                if len(valid) > 0:
                    inversion_ratio = float((valid["retail_price"] < valid["wholesale_price"]).mean())
                else:
                    inversion_ratio = 0.0
            else:
                inversion_ratio = 0.0

            if "retailer_order_index" in g.columns and not g["retailer_order_index"].isna().all():
                retailer_willingness = float(recent4["retailer_order_index"].mean())
            else:
                retailer_willingness = float((recent4["actual_sales"].sum() + 1e-6) / (recent4["quota"].sum() + 1e-6))

            policy_idx = float(recent4["policy_index"].mean()) if "policy_index" in g.columns and not g["policy_index"].isna().all() else 0.5
            competitor_idx = float(recent4["competitor_index"].mean()) if "competitor_index" in g.columns and not g["competitor_index"].isna().all() else 0.5
            external_risk = 0.55 * policy_idx + 0.45 * competitor_idx

            metrics[key] = {
                "demand_momentum": float(demand_momentum),
                "price_inversion_ratio": inversion_ratio,
                "retailer_willingness": retailer_willingness,
                "external_risk": external_risk,
            }

        return ExternalMetrics(by_group=metrics)
