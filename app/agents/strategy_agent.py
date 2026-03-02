from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Tuple

from app.agents.segment_config import get_strategy_params, infer_segment


def clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


@dataclass
class StrategyResult:
    by_group: Dict[Tuple[str, str], Dict[str, object]]


class StrategyAgent:
    def run(
        self,
        internal_metrics: Dict[Tuple[str, str], Dict[str, float]],
        external_metrics: Dict[Tuple[str, str], Dict[str, float]],
    ) -> StrategyResult:
        out: Dict[Tuple[str, str], Dict[str, object]] = {}

        for key, m in internal_metrics.items():
            e = external_metrics.get(key, {})
            segment = infer_segment(key[1])
            p = get_strategy_params(segment)

            avg_sales_4 = m["avg_sales_4"]
            sell_through = m["sell_through_4"]
            inv_pressure = m["inventory_pressure"]
            momentum = clamp(float(e.get("demand_momentum", 0.0)), -0.3, 0.3)
            inversion = float(e.get("price_inversion_ratio", 0.0))
            risk = float(e.get("external_risk", 0.5))
            willingness = float(e.get("retailer_willingness", 1.0))

            base = avg_sales_4 * (1.0 + 0.45 * momentum)
            tags: List[str] = []

            if inversion > p["price_inversion_threshold"]:
                base *= 0.90
                tags.append("price_protect")
            if inv_pressure > p["inventory_pressure_threshold"]:
                base *= 0.92
                tags.append("de_stock")
            if sell_through > 0.98 and momentum > 0:
                base *= 1.06
                tags.append("demand_capture")
            if willingness < 0.85:
                base *= 0.95
                tags.append("retailer_cautious")
            if risk > 0.65:
                base *= 0.95
                tags.append("external_risk_control")

            profit_tilt = (m["profit_share"] - 0.03) * 0.12 * p["profit_weight"]
            base *= clamp(1.0 + profit_tilt, 0.92, 1.08)

            if not tags:
                tags.append("balanced")

            floor_quota = avg_sales_4 * p["base_floor"]
            cap_quota = max(avg_sales_4 * p["base_cap"], m["avg_quota_4"] * 1.10)
            target_quota = clamp(base, floor_quota, cap_quota)

            out[key] = {
                "target_quota": float(target_quota),
                "tags": tags + [segment],
            }

        return StrategyResult(by_group=out)
