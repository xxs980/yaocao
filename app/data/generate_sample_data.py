from __future__ import annotations

from pathlib import Path

from build_mock_history import generate_history


SAMPLE_REGIONS = [
    ("成都市", "锦江区", 1.15),
    ("成都市", "青羊区", 1.08),
    ("成都市", "武侯区", 1.12),
    ("绵阳市", "涪城区", 0.98),
    ("眉山市", "东坡区", 0.86),
    ("宜宾市", "翠屏区", 0.92),
]


if __name__ == "__main__":
    out = Path(__file__).resolve().parent.parent / "static" / "sample_data.csv"
    generate_history(out, weeks=30, seed=42, regions=SAMPLE_REGIONS)
    print(f"generated: {out}")
