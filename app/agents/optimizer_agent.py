from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Tuple

import pandas as pd


def clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def season_stage(max_week: int) -> str:
    cycle = ((max_week - 1) % 13) / 13.0
    if cycle < 0.15:
        return "peak"
    if cycle < 0.40:
        return "normal"
    if cycle < 0.70:
        return "low"
    if cycle < 0.90:
        return "pre_holiday"
    return "destock"


def segment_from_tags(tags: object) -> str:
    if not tags:
        return "mass"
    t = tags if isinstance(tags, list) else [str(tags)]
    if "premium" in t:
        return "premium"
    if "mid" in t:
        return "mid"
    return "mass"


def seasonal_segment_factor(stage: str, segment: str) -> float:
    table = {
        "peak": {"premium": 1.10, "mid": 1.05, "mass": 0.96},
        "pre_holiday": {"premium": 1.08, "mid": 1.04, "mass": 0.97},
        "low": {"premium": 0.94, "mid": 0.99, "mass": 1.06},
        "destock": {"premium": 0.93, "mid": 0.98, "mass": 1.07},
        "normal": {"premium": 1.00, "mid": 1.00, "mass": 1.00},
    }
    return table.get(stage, table["normal"]).get(segment, 1.0)


@dataclass
class OptimizationResult:
    by_group: Dict[Tuple[str, str], Dict[str, float]]


class AllocationOptimizerAgent:
    """
    毛利导向 + 政策季节约束的区县配额分配。
    """

    def run(
        self,
        df: pd.DataFrame,
        strategy_targets: Dict[Tuple[str, str], Dict[str, object]],
        internal_metrics: Dict[Tuple[str, str], Dict[str, float]],
        external_metrics: Dict[Tuple[str, str], Dict[str, float]],
    ) -> OptimizationResult:
        out: Dict[Tuple[str, str], Dict[str, float]] = {}

        max_week = int(df["week"].max())
        stage = season_stage(max_week)

        margin_map = (
            df.sort_values("week")
            .groupby(["district_county", "cigarette_type"], as_index=True)
            .apply(lambda g: float(g.tail(8)["gross_margin_rate"].mean()))
            .to_dict()
        )

        districts = df["district_county"].unique().tolist()
        for district in districts:
            keys = [k for k in strategy_targets if k[0] == district]
            if not keys:
                continue

            district_df = df[df["district_county"] == district].sort_values("week")
            recent4 = district_df.groupby("week", as_index=False)["quota"].sum().tail(4)
            baseline_total = float(recent4["quota"].mean()) if len(recent4) > 0 else 0.0

            momentum_mean = sum(external_metrics[k]["demand_momentum"] for k in keys) / len(keys)
            risk_mean = sum(external_metrics[k]["external_risk"] for k in keys) / len(keys)

            # 政策/风险高时，区县总量更保守
            policy_guard = clamp(1.0 - 0.10 * max(0.0, risk_mean - 0.55), 0.90, 1.02)
            district_target_total = baseline_total * (1.0 + 0.08 * momentum_mean - 0.06 * (risk_mean - 0.5)) * policy_guard

            bounds = {}
            scores = {}
            min_sum = 0.0
            max_sum = 0.0

            for key in keys:
                m = internal_metrics[key]
                e = external_metrics[key]
                target = float(strategy_targets[key]["target_quota"])
                segment = segment_from_tags(strategy_targets[key].get("tags", []))

                season_factor = seasonal_segment_factor(stage, segment)
                risk_penalty = clamp(1.0 - 0.18 * e["external_risk"], 0.82, 1.02)

                min_floor = max(m["avg_sales_4"] * 0.70, target * 0.68)
                max_cap = min(m["avg_quota_4"] * 1.32, target * 1.38)

                # 高风险下收缩上限，防止过度投放
                max_cap *= risk_penalty
                if max_cap < min_floor:
                    max_cap = min_floor

                margin_hist = float(margin_map.get(key, 0.10))
                demand_score = clamp(e["retailer_willingness"] * (1.0 + 0.6 * e["demand_momentum"]), 0.60, 1.25)
                price_stability = clamp(1.0 - 0.9 * e["price_inversion_ratio"], 0.50, 1.05)
                profit_signal = clamp(0.7 + 3.0 * m["profit_share"], 0.70, 1.35)

                # 毛利最大化代理目标：毛利 * 需求 * 稳价 * 利润贡献 * 季节偏好
                score = max(0.01, margin_hist * demand_score * price_stability * profit_signal * season_factor)

                bounds[key] = (min_floor, max_cap)
                scores[key] = score
                min_sum += min_floor
                max_sum += max_cap

            district_target_total = clamp(district_target_total, min_sum, max_sum)

            allocation = {k: bounds[k][0] for k in keys}
            remain = district_target_total - min_sum

            for _ in range(8):
                if remain <= 1e-6:
                    break

                active = [k for k in keys if allocation[k] < bounds[k][1] - 1e-6]
                if not active:
                    break

                total_score = sum(scores[k] for k in active)
                if total_score <= 1e-9:
                    break

                consumed = 0.0
                for k in active:
                    headroom = bounds[k][1] - allocation[k]
                    add = remain * (scores[k] / total_score)
                    add = min(add, headroom)
                    allocation[k] += add
                    consumed += add

                if consumed <= 1e-6:
                    break
                remain -= consumed

            if remain > 1e-4:
                active = sorted(keys, key=lambda x: scores[x], reverse=True)
                for k in active:
                    headroom = bounds[k][1] - allocation[k]
                    if headroom <= 0:
                        continue
                    add = min(headroom, remain)
                    allocation[k] += add
                    remain -= add
                    if remain <= 1e-6:
                        break

            for k in keys:
                out[k] = {"final_quota": allocation[k]}

        return OptimizationResult(by_group=out)
