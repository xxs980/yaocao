from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Tuple

import numpy as np
import pandas as pd

from app.agents.segment_config import get_margin_params, infer_segment


@dataclass
class MarginResult:
    by_group: Dict[Tuple[str, str], Dict[str, float]]


class MarginEstimatorAgent:
    def run(
        self,
        df: pd.DataFrame,
        internal_metrics: Dict[Tuple[str, str], Dict[str, float]],
        external_metrics: Dict[Tuple[str, str], Dict[str, float]],
        optimized_quota: Dict[Tuple[str, str], Dict[str, float]],
    ) -> MarginResult:
        out: Dict[Tuple[str, str], Dict[str, float]] = {}
        grouped = df.sort_values("week").groupby(["district_county", "cigarette_type"])

        for key, g in grouped:
            g = g.sort_values("week")
            recent8 = g.tail(8)
            weights = np.linspace(1.0, 2.0, len(recent8))
            base_margin = float(np.average(recent8["gross_margin_rate"].to_numpy(), weights=weights))

            segment = infer_segment(key[1])
            p = get_margin_params(segment)

            m = internal_metrics[key]
            e = external_metrics[key]
            q = optimized_quota[key]["final_quota"]

            sales_ref = max(m["avg_sales_4"], 1.0)
            quota_gap = (q - sales_ref) / sales_ref

            margin = base_margin
            margin += p["trend_weight"] * m["margin_trend_slope"]
            margin += 0.012 * e["demand_momentum"]
            margin -= 0.018 * e["price_inversion_ratio"]
            margin -= p["over_supply_penalty"] * max(0.0, quota_gap)
            margin = max(0.02, min(0.35, margin))

            history_factor = min(1.0, m["history_weeks"] / 30.0)
            vol_penalty = min(0.4, m["demand_volatility"])
            confidence = 0.55 + 0.35 * history_factor - 0.25 * vol_penalty
            confidence = max(0.30, min(0.95, confidence))

            out[key] = {
                "expected_margin_rate": margin,
                "confidence": confidence,
            }

        return MarginResult(by_group=out)
