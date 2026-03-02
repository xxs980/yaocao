from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict


def _config_path() -> Path:
    return Path(__file__).resolve().parent.parent / "config" / "segment_params.json"


@lru_cache(maxsize=1)
def load_segment_config() -> Dict[str, Any]:
    with _config_path().open("r", encoding="utf-8-sig") as f:
        return json.load(f)


def clear_segment_config_cache() -> None:
    load_segment_config.cache_clear()


def infer_segment(cigarette_type: str) -> str:
    cfg = load_segment_config()["segments"]
    if cigarette_type in set(cfg["premium"]["types"]):
        return "premium"
    if cigarette_type in set(cfg["mid"]["types"]):
        return "mid"
    return "mass"


def get_strategy_params(segment: str) -> Dict[str, float]:
    return load_segment_config()["segments"][segment]["strategy"]


def get_margin_params(segment: str) -> Dict[str, float]:
    return load_segment_config()["segments"][segment]["margin"]
