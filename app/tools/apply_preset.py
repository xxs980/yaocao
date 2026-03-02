from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path


PRESET_MAP = {
    "stability_first": "stability_first.json",
    "profit_first": "profit_first.json",
    "volume_first": "volume_first.json",
}


def validate_json(path: Path) -> None:
    with path.open("r", encoding="utf-8-sig") as f:
        data = json.load(f)

    if "segments" not in data:
        raise ValueError("invalid preset: missing segments")
    for seg in ["premium", "mid", "mass"]:
        if seg not in data["segments"]:
            raise ValueError(f"invalid preset: missing segment {seg}")
        if "strategy" not in data["segments"][seg] or "margin" not in data["segments"][seg]:
            raise ValueError(f"invalid preset: missing strategy/margin for {seg}")


def main() -> None:
    if len(sys.argv) != 2:
        print("Usage: python app/tools/apply_preset.py <stability_first|profit_first|volume_first>")
        raise SystemExit(1)

    preset = sys.argv[1].strip()
    if preset not in PRESET_MAP:
        print(f"Unknown preset: {preset}")
        print(f"Available: {', '.join(PRESET_MAP.keys())}")
        raise SystemExit(1)

    root = Path(__file__).resolve().parent.parent
    src = root / "config" / "presets" / PRESET_MAP[preset]
    dst = root / "config" / "segment_params.json"
    bak = root / "config" / "segment_params.backup.json"

    validate_json(src)
    if dst.exists():
        shutil.copyfile(dst, bak)

    shutil.copyfile(src, dst)
    print(f"Applied preset: {preset}")
    print(f"Target config: {dst}")
    print(f"Backup created: {bak}")


if __name__ == "__main__":
    main()
