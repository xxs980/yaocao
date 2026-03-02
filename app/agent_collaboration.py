from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List

import pandas as pd

from app.llm_client import OpenAICompatClient, extract_json_block
from app.schemas import RecommendationResponse


@dataclass
class AgentSpec:
    id: str
    name: str
    goal: str
    role_card: str
    output_contract: str


class AgentCollaborationEngine:
    def __init__(self) -> None:
        self.client = OpenAICompatClient()
        self.experts = [
            AgentSpec(
                id="demand_agent",
                name="需求洞察智能体",
                goal="识别需求动量和终端进货意愿变化",
                role_card=(
                    "你是需求侧负责人。优先看 sell-through、最近4周销量动量、终端订货意愿。"
                    "你不能只谈增长，必须说明增长是否可持续。"
                ),
                output_contract=(
                    "{\"agent\":\"demand_agent\",\"findings\":[\"...\"],\"actions\":[\"...\"],"
                    "\"quota_bias\":\"increase|decrease|hold\",\"risk_level\":\"low|medium|high\","
                    "\"confidence\":0.0,\"evidence\":[\"...\"]}"
                ),
            ),
            AgentSpec(
                id="inventory_agent",
                name="库存健康智能体",
                goal="识别库存积压风险和周转压力",
                role_card=(
                    "你是库存与周转负责人。优先控制慢销积压，确保资金占压风险可控。"
                    "任何建议都要给出去库存动作。"
                ),
                output_contract=(
                    "{\"agent\":\"inventory_agent\",\"findings\":[\"...\"],\"actions\":[\"...\"],"
                    "\"quota_bias\":\"increase|decrease|hold\",\"risk_level\":\"low|medium|high\","
                    "\"confidence\":0.0,\"evidence\":[\"...\"]}"
                ),
            ),
            AgentSpec(
                id="price_agent",
                name="价盘稳定智能体",
                goal="识别倒挂风险并提出稳价动作",
                role_card=(
                    "你是价盘负责人。出现倒挂信号时，稳价优先于冲量。"
                    "必须给出触发阈值和应急动作。"
                ),
                output_contract=(
                    "{\"agent\":\"price_agent\",\"findings\":[\"...\"],\"actions\":[\"...\"],"
                    "\"quota_bias\":\"increase|decrease|hold\",\"risk_level\":\"low|medium|high\","
                    "\"confidence\":0.0,\"evidence\":[\"...\"]}"
                ),
            ),
            AgentSpec(
                id="profit_agent",
                name="利润优化智能体",
                goal="识别高毛利结构机会并给出配额倾斜建议",
                role_card=(
                    "你是利润负责人。目标是提升综合毛利率和高毛利品规占比，"
                    "但不能突破价盘和库存安全边界。"
                ),
                output_contract=(
                    "{\"agent\":\"profit_agent\",\"findings\":[\"...\"],\"actions\":[\"...\"],"
                    "\"quota_bias\":\"increase|decrease|hold\",\"risk_level\":\"low|medium|high\","
                    "\"confidence\":0.0,\"evidence\":[\"...\"]}"
                ),
            ),
        ]
        self.coordinator = AgentSpec(
            id="coordinator_agent",
            name="协同决策智能体",
            goal="汇总专家意见并形成统一周策略",
            role_card=(
                "你是周配额决策主持人。你的职责是处理冲突、制定执行顺序、给出可追踪 KPI。"
            ),
            output_contract=(
                "{\"weekly_strategy\":[\"...\"],\"allocation_rules\":[\"...\"],\"policy_actions\":[\"...\"],"
                "\"seasonal_actions\":[\"...\"],\"risks\":[\"...\"],\"kpis\":[\"...\"]}"
            ),
        )
        self.governor = AgentSpec(
            id="governor_agent",
            name="治理审校智能体",
            goal="审校草案是否违反稳价、库存和合规边界",
            role_card=(
                "你是风控治理负责人。你不产出新策略，只负责指出草案问题和强制修正项。"
            ),
            output_contract=(
                "{\"verdict\":\"pass|revise\",\"conflicts\":[\"...\"],\"mandatory_fixes\":[\"...\"],\"kpi_guardrails\":[\"...\"]}"
            ),
        )

    @staticmethod
    def _season_label(week: int) -> str:
        cycle = ((week - 1) % 13) / 13.0
        if cycle < 0.15:
            return "旺季窗口"
        if cycle < 0.40:
            return "平季窗口"
        if cycle < 0.70:
            return "淡季窗口"
        if cycle < 0.90:
            return "节前补货窗口"
        return "季末去库窗口"

    @staticmethod
    def _to_list(v: object) -> List[str]:
        if isinstance(v, list):
            return [str(x) for x in v if str(x).strip()]
        if isinstance(v, str) and v.strip():
            return [v.strip()]
        return []

    @staticmethod
    def _safe_float(v: object, default: float = 0.5) -> float:
        try:
            f = float(v)
        except Exception:
            return default
        return max(0.0, min(1.0, f))

    def _build_context(self, df: pd.DataFrame, recommendation: RecommendationResponse) -> str:
        max_week = int(df["week"].max())
        recent4 = df[df["week"] > max_week - 4]
        recent12 = df[df["week"] > max_week - 12]

        city_view = (
            recent4.groupby("city", as_index=False)
            .agg(quota=("quota", "sum"), sales=("actual_sales", "sum"), margin=("gross_margin_rate", "mean"))
            .sort_values("sales", ascending=False)
            .head(10)
        )
        city_view["sell_through"] = city_view["sales"] / city_view["quota"].replace(0, 1)

        sku_view = (
            recent4.groupby("cigarette_type", as_index=False)
            .agg(quota=("quota", "sum"), sales=("actual_sales", "sum"), margin=("gross_margin_rate", "mean"))
            .sort_values("margin", ascending=False)
            .head(12)
        )
        sku_view["sell_through"] = sku_view["sales"] / sku_view["quota"].replace(0, 1)

        policy_idx = float(recent4["policy_index"].mean()) if "policy_index" in recent4.columns else 0.5
        competitor_idx = float(recent4["competitor_index"].mean()) if "competitor_index" in recent4.columns else 0.5

        if "retail_price" in recent12.columns and "wholesale_price" in recent12.columns:
            price_df = recent12.dropna(subset=["retail_price", "wholesale_price"]).copy()
            inversion_rate = float((price_df["retail_price"] < price_df["wholesale_price"]).mean()) if len(price_df) else 0.0
        else:
            inversion_rate = 0.0

        recent4_sales = float(recent4["actual_sales"].sum())
        prev4 = df[(df["week"] <= max_week - 4) & (df["week"] > max_week - 8)]
        prev4_sales = float(prev4["actual_sales"].sum()) if len(prev4) else recent4_sales
        demand_momentum = (recent4_sales - prev4_sales) / (prev4_sales + 1e-6)
        season_label = self._season_label(max_week)

        reco_df = pd.DataFrame(
            [
                {
                    "district_county": x.district_county,
                    "cigarette_type": x.cigarette_type,
                    "recommended_quota": x.recommended_quota,
                    "expected_margin_rate": x.expected_margin_rate,
                    "tags": "|".join(x.strategy_tags),
                }
                for x in recommendation.items
            ]
        )
        reco_top = reco_df.sort_values("expected_margin_rate", ascending=False).head(15)

        protocol = (
            "[协同协议]\n"
            "1) 全体智能体必须先满足稳价和库存安全，再追求利润增长。\n"
            "2) 每个动作必须写清触发条件和监控指标。\n"
            "3) 若出现冲突，由协调者给出优先级和折中方案。\n"
            "4) 输出必须可执行，避免空泛描述。\n"
        )

        return (
            protocol
            + f"\n[季节窗口]\n当前周={max_week}, 季节判定={season_label}\n"
            + f"[政策与竞品]\npolicy_index={policy_idx:.3f}, competitor_index={competitor_idx:.3f}\n"
            + f"[价盘与需求]\nprice_inversion_rate_12w={inversion_rate:.3f}, demand_momentum_4w={demand_momentum:.3f}\n"
            + "\n[最近4周地市概览]\n"
            + city_view.to_csv(index=False)
            + "\n[最近4周品规概览]\n"
            + sku_view.to_csv(index=False)
            + "\n[当前建议中高毛利品规]\n"
            + reco_top.to_csv(index=False)
        )

    def _normalize_expert_output(self, spec: AgentSpec, parsed: Dict[str, object]) -> Dict[str, object]:
        risk = str(parsed.get("risk_level", "medium")).lower()
        if risk not in ("low", "medium", "high"):
            risk = "medium"
        quota_bias = str(parsed.get("quota_bias", "hold")).lower()
        if quota_bias not in ("increase", "decrease", "hold"):
            quota_bias = "hold"

        return {
            "agent": spec.id,
            "findings": self._to_list(parsed.get("findings"))[:6],
            "actions": self._to_list(parsed.get("actions"))[:8],
            "quota_bias": quota_bias,
            "risk_level": risk,
            "confidence": round(self._safe_float(parsed.get("confidence", 0.5), 0.5), 3),
            "evidence": self._to_list(parsed.get("evidence"))[:6],
        }

    def _normalize_final_strategy(self, parsed: Dict[str, object]) -> Dict[str, List[str]]:
        final = {
            "weekly_strategy": self._to_list(parsed.get("weekly_strategy")),
            "allocation_rules": self._to_list(parsed.get("allocation_rules")),
            "policy_actions": self._to_list(parsed.get("policy_actions")),
            "seasonal_actions": self._to_list(parsed.get("seasonal_actions")),
            "risks": self._to_list(parsed.get("risks")),
            "kpis": self._to_list(parsed.get("kpis")),
        }
        if not final["weekly_strategy"]:
            final["weekly_strategy"] = ["以稳价和库存安全为前置约束，执行结构优化配额。"]
        if not final["allocation_rules"]:
            final["allocation_rules"] = ["高毛利高动销适度增配，倒挂和高库存品规收紧。"]
        if not final["policy_actions"]:
            final["policy_actions"] = ["政策指数上行时下调高风险品规投放并加密巡检。"]
        if not final["seasonal_actions"]:
            final["seasonal_actions"] = ["旺季抓结构，淡季去库存，节前防止透支式投放。"]
        if not final["kpis"]:
            final["kpis"] = ["综合毛利率", "价格倒挂率", "库存周转天数", "高毛利品规占比"]
        return final

    @staticmethod
    def _consensus(outputs: Dict[str, Dict[str, object]]) -> tuple[float, List[str]]:
        risk_levels = [str(v.get("risk_level", "medium")).lower() for v in outputs.values()]
        high = sum(1 for r in risk_levels if r == "high")
        medium = sum(1 for r in risk_levels if r == "medium")
        low = sum(1 for r in risk_levels if r == "low")

        quota_biases = [str(v.get("quota_bias", "hold")).lower() for v in outputs.values()]
        inc = sum(1 for b in quota_biases if b == "increase")
        dec = sum(1 for b in quota_biases if b == "decrease")

        score = 0.58 + 0.10 * low - 0.08 * high - 0.02 * medium
        if inc > 0 and dec > 0:
            score -= 0.08
        score = max(0.2, min(0.95, score))

        conflict_points: List[str] = []
        if inc > 0 and dec > 0:
            conflict_points.append("投放方向存在冲突：有专家主张增配，也有专家主张收紧。")
        if high >= 2:
            conflict_points.append("高风险判断较集中，建议执行保守节奏并提高监控频率。")

        all_actions = " | ".join(
            a for v in outputs.values() for a in [str(x) for x in v.get("actions", [])]
        ).lower()
        if "稳价" not in all_actions and "价格" not in all_actions:
            conflict_points.append("专家动作中稳价动作不足，需要补充价盘维护措施。")

        if not conflict_points:
            conflict_points.append("专家意见总体一致，可按协同策略执行。")

        return round(score, 3), conflict_points

    def _call_json(self, messages: List[Dict[str, str]], temperature: float, max_tokens: int) -> Dict[str, object]:
        content = self.client.chat(messages, temperature=temperature, max_tokens=max_tokens)
        return extract_json_block(content)

    def _fallback_final(self, conflict_points: List[str]) -> Dict[str, List[str]]:
        return {
            "weekly_strategy": [
                "先稳价后增利：对倒挂和高库存品规先收紧，再向高毛利高动销品规倾斜。",
                "按区县差异化投放，高端商圈保障结构品规，社区店保障基础品规。",
            ],
            "allocation_rules": [
                "区县总量保持平衡，优先保障动销和周转健康。",
                "高毛利且 sell-through 高于 0.92 的品规可小步增配。",
                "倒挂率或库存压力异常品规立即进入收紧名单。",
            ],
            "policy_actions": [
                "政策指数上行时，暂停高风险品规扩量并加强市场巡检。",
            ],
            "seasonal_actions": [
                "旺季控节奏防透支，淡季优先去库存和稳价。",
            ],
            "risks": conflict_points,
            "kpis": ["综合毛利率", "价格倒挂率", "库存周转天数", "高毛利品规占比"],
        }

    def run(self, df: pd.DataFrame, recommendation: RecommendationResponse) -> Dict[str, object]:
        context = self._build_context(df, recommendation)
        traces: List[Dict[str, str]] = []
        expert_outputs: Dict[str, Dict[str, object]] = {}

        for spec in self.experts:
            prompt = (
                f"你是{spec.name}。目标：{spec.goal}。\n"
                f"角色约束：{spec.role_card}\n"
                "输出要求：\n"
                "- 必须引用至少3条数据证据(evidence)。\n"
                "- actions 必须是可执行动作，不得写空话。\n"
                "- quota_bias 只能是 increase/decrease/hold。\n"
                "仅输出 JSON，不要输出其他文本。\n"
                f"JSON格式: {spec.output_contract}"
            )
            try:
                parsed = self._call_json(
                    [
                        {"role": "system", "content": prompt},
                        {"role": "user", "content": context},
                    ],
                    temperature=0.1,
                    max_tokens=800,
                )
                normalized = self._normalize_expert_output(spec, parsed)
            except Exception as ex:
                normalized = {
                    "agent": spec.id,
                    "findings": [f"调用失败: {ex}"],
                    "actions": ["采用规则引擎保守策略作为兜底"],
                    "quota_bias": "hold",
                    "risk_level": "medium",
                    "confidence": 0.4,
                    "evidence": ["LLM异常"],
                }

            expert_outputs[spec.id] = normalized
            traces.append(
                {
                    "time": datetime.now().isoformat(timespec="seconds"),
                    "agent": spec.name,
                    "content": str(normalized),
                }
            )

        consensus_score, conflict_points = self._consensus(expert_outputs)

        draft_prompt = (
            f"你是{self.coordinator.name}，目标：{self.coordinator.goal}。\n"
            f"角色约束：{self.coordinator.role_card}\n"
            "请先处理专家冲突，再形成可执行周策略。\n"
            "要求：\n"
            "- weekly_strategy 必须给出执行优先级。\n"
            "- allocation_rules 要含触发阈值或条件。\n"
            "- policy_actions 和 seasonal_actions 不能为空。\n"
            "仅输出 JSON。\n"
            f"JSON格式: {self.coordinator.output_contract}"
        )

        draft_input = {
            "context": context,
            "experts": expert_outputs,
            "consensus_score": consensus_score,
            "conflict_points": conflict_points,
        }

        try:
            draft = self._call_json(
                [
                    {"role": "system", "content": draft_prompt},
                    {"role": "user", "content": str(draft_input)},
                ],
                temperature=0.05,
                max_tokens=1100,
            )
        except Exception as ex:
            draft = {
                "weekly_strategy": [f"协调草案生成失败，原因: {ex}"],
                "allocation_rules": [],
                "policy_actions": [],
                "seasonal_actions": [],
                "risks": [str(ex)],
                "kpis": [],
            }

        traces.append(
            {
                "time": datetime.now().isoformat(timespec="seconds"),
                "agent": self.coordinator.name,
                "content": str(draft),
            }
        )

        review_prompt = (
            f"你是{self.governor.name}，目标：{self.governor.goal}。\n"
            f"角色约束：{self.governor.role_card}\n"
            "请审校草案是否违反以下底线：稳价优先、库存安全、合规可执行。\n"
            "仅输出 JSON。\n"
            f"JSON格式: {self.governor.output_contract}"
        )

        review_input = {
            "context": context,
            "consensus_score": consensus_score,
            "conflict_points": conflict_points,
            "draft_strategy": draft,
        }

        try:
            review = self._call_json(
                [
                    {"role": "system", "content": review_prompt},
                    {"role": "user", "content": str(review_input)},
                ],
                temperature=0.0,
                max_tokens=700,
            )
        except Exception as ex:
            review = {
                "verdict": "revise",
                "conflicts": [f"审校调用失败: {ex}"],
                "mandatory_fixes": ["采用保守兜底策略并保留稳价动作"],
                "kpi_guardrails": ["价格倒挂率", "库存周转天数", "综合毛利率"],
            }

        traces.append(
            {
                "time": datetime.now().isoformat(timespec="seconds"),
                "agent": self.governor.name,
                "content": str(review),
            }
        )

        finalize_prompt = (
            f"你是{self.coordinator.name}。请根据治理审校结果修订最终策略。\n"
            "若 verdict=revise，必须吸收 mandatory_fixes。\n"
            "仅输出 JSON。\n"
            f"JSON格式: {self.coordinator.output_contract}"
        )
        finalize_input = {
            "draft": draft,
            "review": review,
            "experts": expert_outputs,
            "consensus_score": consensus_score,
        }

        try:
            final_raw = self._call_json(
                [
                    {"role": "system", "content": finalize_prompt},
                    {"role": "user", "content": str(finalize_input)},
                ],
                temperature=0.05,
                max_tokens=1100,
            )
            final = self._normalize_final_strategy(final_raw)
        except Exception:
            final = self._normalize_final_strategy(draft)
            if not final.get("allocation_rules"):
                final = self._fallback_final(conflict_points)

        traces.append(
            {
                "time": datetime.now().isoformat(timespec="seconds"),
                "agent": f"{self.coordinator.name}(定稿)",
                "content": str(final),
            }
        )

        agents = self.experts + [self.coordinator, self.governor]
        return {
            "agents": [{"id": a.id, "name": a.name, "goal": a.goal} for a in agents],
            "traces": traces,
            "final_strategy": final,
            "consensus_score": consensus_score,
            "conflict_points": conflict_points,
        }
