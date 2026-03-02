from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Dict, List

import pandas as pd

from app.schemas import RecommendationResponse


class ExecutionReportBuilder:
    def __init__(self, output_dir: str = "app/static/reports") -> None:
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def build(self, history_df: pd.DataFrame, recommendation: RecommendationResponse, source_data_url: str | None = None) -> Dict[str, object]:
        rec = pd.DataFrame(
            [
                {
                    "district_county": x.district_county,
                    "cigarette_type": x.cigarette_type,
                    "recommended_quota": x.recommended_quota,
                    "expected_margin_rate": x.expected_margin_rate,
                    "confidence": x.confidence,
                    "strategy_tags": "|".join(x.strategy_tags),
                    "explanation": x.explanation,
                }
                for x in recommendation.items
            ]
        )

        max_week = int(history_df["week"].max())
        recent4 = history_df[history_df["week"] > max_week - 4]
        recent8 = history_df[history_df["week"] > max_week - 8]

        city_map = recent4[["district_county", "city"]].dropna().drop_duplicates(subset=["district_county"], keep="last")
        if city_map.empty and "city" in history_df.columns:
            city_map = history_df[["district_county", "city"]].dropna().drop_duplicates(subset=["district_county"], keep="last")

        base_quota = (
            recent4.groupby(["district_county", "cigarette_type"], as_index=False)["quota"]
            .mean()
            .rename(columns={"quota": "baseline_quota"})
        )
        base_margin = (
            recent8.groupby(["district_county", "cigarette_type"], as_index=False)["gross_margin_rate"]
            .mean()
            .rename(columns={"gross_margin_rate": "baseline_margin_rate"})
        )

        m = rec.merge(base_quota, on=["district_county", "cigarette_type"], how="left").merge(
            base_margin, on=["district_county", "cigarette_type"], how="left"
        )
        m = m.merge(city_map, on="district_county", how="left")
        m["city"] = m["city"].fillna("未知地市")

        m["baseline_quota"] = m["baseline_quota"].fillna(0.0)
        m["baseline_margin_rate"] = m["baseline_margin_rate"].fillna(m["expected_margin_rate"])
        m["delta_quota"] = m["recommended_quota"] - m["baseline_quota"]
        m["quota_change_pct"] = m["delta_quota"] / m["baseline_quota"].replace(0, 1) * 100
        m["reco_profit"] = m["recommended_quota"] * m["expected_margin_rate"]
        m["base_profit"] = m["baseline_quota"] * m["baseline_margin_rate"]
        m["profit_delta"] = m["reco_profit"] - m["base_profit"]

        ranked = (
            m.sort_values(["district_county", "profit_delta"], ascending=[True, False])
            .groupby("district_county", as_index=False, group_keys=False)
            .head(10)
            .copy()
        )
        ranked["action"] = ranked["quota_change_pct"].apply(
            lambda x: "increase" if x >= 1.0 else ("decrease" if x <= -1.0 else "hold")
        )

        top10_df = ranked[
            [
                "city",
                "district_county",
                "cigarette_type",
                "action",
                "baseline_quota",
                "recommended_quota",
                "delta_quota",
                "quota_change_pct",
                "baseline_margin_rate",
                "expected_margin_rate",
                "profit_delta",
                "strategy_tags",
                "explanation",
            ]
        ]

        sku_df = (
            m.groupby("cigarette_type", as_index=False)
            .agg(
                baseline_total_quota=("baseline_quota", "sum"),
                recommended_total_quota=("recommended_quota", "sum"),
                baseline_profit=("base_profit", "sum"),
                expected_profit=("reco_profit", "sum"),
            )
            .copy()
        )
        sku_df["delta_quota"] = sku_df["recommended_total_quota"] - sku_df["baseline_total_quota"]
        sku_df["quota_change_pct"] = sku_df["delta_quota"] / sku_df["baseline_total_quota"].replace(0, 1) * 100
        sku_df["profit_delta"] = sku_df["expected_profit"] - sku_df["baseline_profit"]
        sku_df["profit_delta_pct"] = sku_df["profit_delta"] / sku_df["baseline_profit"].replace(0, 1) * 100
        sku_df = sku_df.sort_values("profit_delta", ascending=False)

        county_df = (
            m.groupby(["city", "district_county"], as_index=False)
            .agg(
                baseline_total_quota=("baseline_quota", "sum"),
                recommended_total_quota=("recommended_quota", "sum"),
                baseline_profit=("base_profit", "sum"),
                expected_profit=("reco_profit", "sum"),
            )
            .copy()
        )
        county_df["delta_quota"] = county_df["recommended_total_quota"] - county_df["baseline_total_quota"]
        county_df["quota_change_pct"] = county_df["delta_quota"] / county_df["baseline_total_quota"].replace(0, 1) * 100
        county_df["profit_delta"] = county_df["expected_profit"] - county_df["baseline_profit"]
        county_df["profit_delta_pct"] = county_df["profit_delta"] / county_df["baseline_profit"].replace(0, 1) * 100
        county_df["action"] = county_df["quota_change_pct"].apply(
            lambda x: "increase" if x >= 1.0 else ("decrease" if x <= -1.0 else "hold")
        )
        county_df = county_df.sort_values(["action", "profit_delta"], ascending=[True, False])

        city_df = (
            m.groupby("city", as_index=False)
            .agg(
                baseline_total_quota=("baseline_quota", "sum"),
                recommended_total_quota=("recommended_quota", "sum"),
                baseline_profit=("base_profit", "sum"),
                expected_profit=("reco_profit", "sum"),
            )
            .copy()
        )
        city_df["delta_quota"] = city_df["recommended_total_quota"] - city_df["baseline_total_quota"]
        city_df["quota_change_pct"] = city_df["delta_quota"] / city_df["baseline_total_quota"].replace(0, 1) * 100
        city_df["profit_delta"] = city_df["expected_profit"] - city_df["baseline_profit"]
        city_df["profit_delta_pct"] = city_df["profit_delta"] / city_df["baseline_profit"].replace(0, 1) * 100
        city_df["action"] = city_df["quota_change_pct"].apply(
            lambda x: "increase" if x >= 1.0 else ("decrease" if x <= -1.0 else "hold")
        )
        city_df = city_df.sort_values(["action", "profit_delta"], ascending=[True, False])

        base_q = float(county_df["baseline_total_quota"].sum())
        reco_q = float(county_df["recommended_total_quota"].sum())
        base_p = float(county_df["baseline_profit"].sum())
        reco_p = float(county_df["expected_profit"].sum())
        action_counts = county_df["action"].value_counts().to_dict()

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        top10_file = self.output_dir / f"{stamp}_execution_top10_by_county.csv"
        sku_file = self.output_dir / f"{stamp}_execution_sku_profit_delta.csv"
        county_file = self.output_dir / f"{stamp}_execution_onepager_actions.csv"
        city_file = self.output_dir / f"{stamp}_execution_city_summary.csv"
        brief_file = self.output_dir / f"{stamp}_execution_brief.md"

        top10_df.to_csv(top10_file, index=False, encoding="utf-8-sig")
        sku_df.to_csv(sku_file, index=False, encoding="utf-8-sig")
        county_df.to_csv(county_file, index=False, encoding="utf-8-sig")
        city_df.to_csv(city_file, index=False, encoding="utf-8-sig")

        brief_lines: List[str] = [
            "# Weekly Execution Brief",
            "",
            f"- generated_at: {datetime.now().isoformat(timespec='seconds')}",
            f"- baseline_total_quota: {base_q:.2f}",
            f"- recommended_total_quota: {reco_q:.2f}",
            f"- quota_change_pct: {(reco_q / base_q - 1) * 100:.2f}%",
            f"- profit_change_pct: {(reco_p / base_p - 1) * 100:.2f}%",
            "",
            "## Action Mix",
        ]
        for k, v in action_counts.items():
            brief_lines.append(f"- {k}: {v} counties")
        brief_file.write_text("\n".join(brief_lines), encoding="utf-8")

        city_preview = city_df.sort_values("profit_delta", ascending=False).head(8)[
            ["city", "action", "profit_delta_pct", "quota_change_pct"]
        ]
        sku_preview = sku_df.head(8)[
            ["cigarette_type", "profit_delta", "profit_delta_pct", "quota_change_pct"]
        ]

        return {
            "summary": {
                "baseline_total_quota": round(base_q, 2),
                "recommended_total_quota": round(reco_q, 2),
                "quota_change_pct": round((reco_q / base_q - 1) * 100, 2),
                "baseline_profit": round(base_p, 2),
                "expected_profit": round(reco_p, 2),
                "profit_change_pct": round((reco_p / base_p - 1) * 100, 2),
                "action_mix": action_counts,
            },
            "files": {
                "top10_by_county": "/static/reports/" + top10_file.name,
                "sku_profit_delta": "/static/reports/" + sku_file.name,
                "onepager_actions": "/static/reports/" + county_file.name,
                "city_summary": "/static/reports/" + city_file.name,
                "brief": "/static/reports/" + brief_file.name,
                "source_data": source_data_url,
            },
            "preview": {
                "city_top": city_preview.to_dict(orient="records"),
                "sku_top": sku_preview.to_dict(orient="records"),
            },
        }
