from __future__ import annotations

import argparse
import csv
import random
from pathlib import Path

# 城市-区县基础盘子（power），用于区县总规模差异
REGION_ROWS = [
    ("成都市", "锦江区", 1.15),
    ("成都市", "青羊区", 1.08),
    ("成都市", "武侯区", 1.12),
    ("成都市", "龙泉驿区", 0.98),
    ("成都市", "双流区", 1.02),
    ("绵阳市", "涪城区", 0.98),
    ("绵阳市", "游仙区", 0.90),
    ("德阳市", "旌阳区", 0.90),
    ("南充市", "顺庆区", 0.94),
    ("南充市", "高坪区", 0.88),
    ("宜宾市", "翠屏区", 0.92),
    ("宜宾市", "叙州区", 0.86),
    ("乐山市", "市中区", 0.90),
    ("乐山市", "沙湾区", 0.80),
    ("泸州市", "江阳区", 0.95),
    ("泸州市", "龙马潭区", 0.92),
    ("达州市", "通川区", 0.86),
    ("达州市", "达川区", 0.83),
    ("眉山市", "东坡区", 0.86),
    ("眉山市", "彭山区", 0.78),
    ("遂宁市", "船山区", 0.83),
    ("遂宁市", "安居区", 0.76),
    ("自贡市", "自流井区", 0.80),
    ("攀枝花市", "东区", 0.76),
    ("巴中市", "巴州区", 0.75),
    ("广元市", "利州区", 0.74),
    ("内江市", "市中区", 0.79),
    ("广安市", "广安区", 0.78),
    ("资阳市", "雁江区", 0.77),
    ("雅安市", "雨城区", 0.72),
]

# 城市消费结构偏好：premium/mid/mass
CITY_PROFILE = {
    "成都市": {"premium": 1.18, "mid": 1.04, "mass": 0.94, "order": 1.03, "risk": 0.46},
    "绵阳市": {"premium": 1.02, "mid": 1.02, "mass": 0.98, "order": 1.01, "risk": 0.49},
    "德阳市": {"premium": 0.98, "mid": 1.00, "mass": 1.01, "order": 1.00, "risk": 0.50},
    "南充市": {"premium": 0.95, "mid": 0.99, "mass": 1.04, "order": 0.99, "risk": 0.52},
    "宜宾市": {"premium": 1.00, "mid": 1.01, "mass": 1.00, "order": 1.00, "risk": 0.50},
    "乐山市": {"premium": 0.96, "mid": 1.00, "mass": 1.03, "order": 0.99, "risk": 0.52},
    "泸州市": {"premium": 1.04, "mid": 1.02, "mass": 0.98, "order": 1.01, "risk": 0.49},
    "达州市": {"premium": 0.90, "mid": 0.97, "mass": 1.08, "order": 0.97, "risk": 0.55},
    "眉山市": {"premium": 0.95, "mid": 0.99, "mass": 1.04, "order": 0.99, "risk": 0.53},
    "遂宁市": {"premium": 0.92, "mid": 0.98, "mass": 1.06, "order": 0.98, "risk": 0.54},
    "自贡市": {"premium": 0.93, "mid": 0.98, "mass": 1.06, "order": 0.98, "risk": 0.54},
    "攀枝花市": {"premium": 1.00, "mid": 1.00, "mass": 1.00, "order": 1.00, "risk": 0.51},
    "巴中市": {"premium": 0.88, "mid": 0.96, "mass": 1.10, "order": 0.96, "risk": 0.56},
    "广元市": {"premium": 0.90, "mid": 0.97, "mass": 1.08, "order": 0.97, "risk": 0.55},
    "内江市": {"premium": 0.92, "mid": 0.98, "mass": 1.06, "order": 0.98, "risk": 0.54},
    "广安市": {"premium": 0.91, "mid": 0.97, "mass": 1.08, "order": 0.97, "risk": 0.55},
    "资阳市": {"premium": 0.90, "mid": 0.97, "mass": 1.08, "order": 0.97, "risk": 0.55},
    "雅安市": {"premium": 0.89, "mid": 0.96, "mass": 1.09, "order": 0.96, "risk": 0.56},
}

# 22个规格，按档位设置基准
TYPE_CONFIG = {
    "中华(软)": {"segment": "premium", "quota": 96, "margin": 0.248, "price": 56.0, "sell_rate": 0.86},
    "中华(硬)": {"segment": "premium", "quota": 82, "margin": 0.232, "price": 44.0, "sell_rate": 0.88},
    "和天下(硬)": {"segment": "premium", "quota": 45, "margin": 0.278, "price": 78.0, "sell_rate": 0.82},
    "黄鹤楼(1916)": {"segment": "premium", "quota": 38, "margin": 0.286, "price": 85.0, "sell_rate": 0.80},
    "南京(九五)": {"segment": "premium", "quota": 40, "margin": 0.272, "price": 74.0, "sell_rate": 0.81},
    "天子(软黄)": {"segment": "premium", "quota": 52, "margin": 0.236, "price": 50.0, "sell_rate": 0.84},
    "玉溪(软)": {"segment": "mid", "quota": 152, "margin": 0.196, "price": 38.0, "sell_rate": 0.90},
    "芙蓉王(硬)": {"segment": "mid", "quota": 188, "margin": 0.178, "price": 31.0, "sell_rate": 0.92},
    "黄鹤楼(软蓝)": {"segment": "mid", "quota": 142, "margin": 0.168, "price": 27.8, "sell_rate": 0.91},
    "苏烟(五星红中)": {"segment": "mid", "quota": 110, "margin": 0.182, "price": 35.0, "sell_rate": 0.89},
    "利群(阳光)": {"segment": "mid", "quota": 128, "margin": 0.171, "price": 33.0, "sell_rate": 0.90},
    "云烟(软珍品)": {"segment": "mid", "quota": 136, "margin": 0.176, "price": 34.0, "sell_rate": 0.90},
    "双喜(硬经典)": {"segment": "mid", "quota": 165, "margin": 0.162, "price": 26.0, "sell_rate": 0.92},
    "七匹狼(软红)": {"segment": "mid", "quota": 120, "margin": 0.166, "price": 24.0, "sell_rate": 0.91},
    "利群(新版)": {"segment": "mass", "quota": 366, "margin": 0.112, "price": 18.2, "sell_rate": 0.93},
    "云烟(紫)": {"segment": "mass", "quota": 452, "margin": 0.086, "price": 13.5, "sell_rate": 0.95},
    "红塔山(经典100)": {"segment": "mass", "quota": 398, "margin": 0.091, "price": 14.0, "sell_rate": 0.95},
    "白沙(精品二代)": {"segment": "mass", "quota": 336, "margin": 0.094, "price": 16.0, "sell_rate": 0.94},
    "黄金叶(乐途)": {"segment": "mass", "quota": 302, "margin": 0.098, "price": 17.5, "sell_rate": 0.93},
    "娇子(硬阳光)": {"segment": "mass", "quota": 284, "margin": 0.102, "price": 18.0, "sell_rate": 0.93},
    "南京(红)": {"segment": "mass", "quota": 246, "margin": 0.106, "price": 20.0, "sell_rate": 0.92},
    "玉溪(硬)": {"segment": "mass", "quota": 228, "margin": 0.108, "price": 22.0, "sell_rate": 0.91},
}

HEADER = [
    "week",
    "city",
    "district_county",
    "cigarette_type",
    "quota",
    "actual_sales",
    "gross_margin_rate",
    "inventory",
    "retail_price",
    "wholesale_price",
    "retailer_order_index",
    "policy_index",
    "competitor_index",
]


def season_factor(week: int) -> float:
    cycle = ((week - 1) % 13) / 13.0
    if cycle < 0.15:
        return 1.08
    if cycle < 0.40:
        return 1.00
    if cycle < 0.70:
        return 0.97
    if cycle < 0.90:
        return 1.03
    return 0.95


def market_heat(week: int) -> float:
    # 周期性市场热度扰动
    phase = (week % 9) / 9.0
    return 1.0 + (phase - 0.5) * 0.06


def generate_history(output: Path, weeks: int, seed: int, regions: list[tuple[str, str, float]] | None = None) -> None:
    random.seed(seed)
    rows = regions if regions else REGION_ROWS
    output.parent.mkdir(parents=True, exist_ok=True)

    with output.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(HEADER)

        for week in range(1, weeks + 1):
            sf = season_factor(week)
            mh = market_heat(week)

            for city, district, region_power in rows:
                profile = CITY_PROFILE.get(city, {"premium": 1.0, "mid": 1.0, "mass": 1.0, "order": 1.0, "risk": 0.5})

                for ctype, cfg in TYPE_CONFIG.items():
                    seg_factor = profile[cfg["segment"]]
                    trend = 1.0 + (week - weeks / 2) * random.uniform(-0.0013, 0.0018)
                    noise = random.uniform(0.91, 1.09)
                    quota = cfg["quota"] * region_power * seg_factor * sf * mh * trend * noise

                    base_sell = cfg["sell_rate"] * profile["order"]
                    sell_rate = min(1.03, max(0.74, base_sell + random.uniform(-0.08, 0.07)))
                    actual_sales = quota * sell_rate

                    margin = cfg["margin"] + random.uniform(-0.017, 0.015)
                    margin = max(0.05, min(0.33, margin))

                    wholesale = cfg["price"] * random.uniform(0.99, 1.01)
                    retail = wholesale * random.uniform(1.02, 1.12)
                    inversion_prob = 0.05 if cfg["segment"] == "mass" else 0.03
                    if random.random() < inversion_prob:
                        retail = wholesale * random.uniform(0.965, 0.995)

                    inventory = max(0.0, quota - actual_sales) * random.uniform(0.84, 1.34)
                    retailer_order_index = max(0.70, min(1.12, sell_rate + random.uniform(-0.07, 0.06)))
                    policy_index = max(0.30, min(0.78, profile["risk"] + random.uniform(-0.12, 0.10)))
                    competitor_index = max(0.28, min(0.82, profile["risk"] + random.uniform(-0.15, 0.12)))

                    writer.writerow(
                        [
                            week,
                            city,
                            district,
                            ctype,
                            round(quota, 2),
                            round(actual_sales, 2),
                            round(margin, 4),
                            round(inventory, 2),
                            round(retail, 2),
                            round(wholesale, 2),
                            round(retailer_order_index, 3),
                            round(policy_index, 3),
                            round(competitor_index, 3),
                        ]
                    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--weeks", type=int, default=30)
    parser.add_argument("--seed", type=int, default=20260302)
    parser.add_argument("--output", type=str, default="app/static/history_30w_mock_sichuan.csv")
    args = parser.parse_args()

    out = Path(args.output)
    generate_history(out, args.weeks, args.seed)
    print(f"generated -> {out.resolve()}")
