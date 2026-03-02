from __future__ import annotations

from datetime import datetime
from typing import Dict, List

import pandas as pd

from app.agents.data_agent import DataValidationAgent
from app.agents.external_agent import ExternalAnalysisAgent
from app.agents.internal_agent import InternalAnalysisAgent
from app.agents.margin_agent import MarginEstimatorAgent
from app.agents.optimizer_agent import AllocationOptimizerAgent
from app.agents.strategy_agent import StrategyAgent
from app.schemas import RecommendationItem, RecommendationResponse


class MultiAgentQuotaPlanner:
    def __init__(self) -> None:
        self.data_agent = DataValidationAgent()
        self.internal_agent = InternalAnalysisAgent()
        self.external_agent = ExternalAnalysisAgent()
        self.strategy_agent = StrategyAgent()
        self.optimizer_agent = AllocationOptimizerAgent()
        self.margin_agent = MarginEstimatorAgent()

    def run(self, raw_df: pd.DataFrame) -> RecommendationResponse:
        validate = self.data_agent.run(raw_df)
        df = validate.dataframe

        internal = self.internal_agent.run(df).by_group
        external = self.external_agent.run(df).by_group
        strategy = self.strategy_agent.run(internal, external).by_group
        optimized = self.optimizer_agent.run(df, strategy, internal, external).by_group
        margin = self.margin_agent.run(df, internal, external, optimized).by_group

        items: List[RecommendationItem] = []
        for key in sorted(optimized.keys(), key=lambda k: (k[0], k[1])):
            district, ctype = key
            quota = int(round(optimized[key]["final_quota"]))
            expected_margin = round(float(margin[key]["expected_margin_rate"]), 4)
            confidence = round(float(margin[key]["confidence"]), 4)
            tags = list(strategy[key]["tags"])

            exp = self._build_explanation(internal[key], external[key], quota)
            items.append(
                RecommendationItem(
                    district_county=district,
                    cigarette_type=ctype,
                    recommended_quota=max(0, quota),
                    expected_margin_rate=expected_margin,
                    confidence=confidence,
                    strategy_tags=tags,
                    explanation=exp,
                )
            )

        return RecommendationResponse(
            total_rows=len(items),
            generated_at=datetime.now().isoformat(timespec="seconds"),
            assumptions=validate.assumptions,
            items=items,
        )

    @staticmethod
    def _build_explanation(i: Dict[str, float], e: Dict[str, float], quota: int) -> str:
        trend = "上升" if e["demand_momentum"] > 0.03 else "走平" if e["demand_momentum"] >= -0.03 else "下滑"
        inversion = "存在倒挂风险" if e["price_inversion_ratio"] > 0.2 else "价格基本稳定"
        return (
            f"近4周动销率{i['sell_through_4']:.2f}，需求{trend}，{inversion}；"
            f"库存压力{i['inventory_pressure']:.2f}，建议下周配额约{quota}。"
        )
