from __future__ import annotations

import io
import json
import re
from dataclasses import dataclass
from typing import Dict, List, Tuple

import pandas as pd

from app.llm_client import OpenAICompatClient, extract_json_block

REQUIRED_COLUMNS = [
    "week",
    "district_county",
    "cigarette_type",
    "quota",
    "actual_sales",
    "gross_margin_rate",
]

CANONICAL_COLUMNS = REQUIRED_COLUMNS + [
    "city",
    "inventory",
    "retail_price",
    "wholesale_price",
    "retailer_order_index",
    "policy_index",
    "competitor_index",
]

COLUMN_ALIASES: Dict[str, List[str]] = {
    "week": ["week", "周", "周次", "第几周", "week_no", "weeknum"],
    "city": ["city", "地市", "城市", "市州"],
    "district_county": ["district_county", "district", "county", "区县", "区/县", "区县名称"],
    "cigarette_type": ["cigarette_type", "sku", "brand", "spec", "品规", "烟名", "卷烟", "卷烟品规", "卷烟名称"],
    "quota": ["quota", "配额", "计划量", "投放量", "分配量"],
    "actual_sales": ["actual_sales", "sales", "销量", "销售量", "实际销量", "销售额", "动销量"],
    "gross_margin_rate": ["gross_margin_rate", "margin", "gross_margin", "毛利率", "综合毛利率", "毛利"],
    "inventory": ["inventory", "库存", "库存量", "库存结余"],
    "retail_price": ["retail_price", "retail", "终端价", "零售价", "零售价格"],
    "wholesale_price": ["wholesale_price", "wholesale", "批发价", "批发价格", "进货价"],
    "retailer_order_index": ["retailer_order_index", "order_index", "订货意愿", "订货指数", "进货意愿"],
    "policy_index": ["policy_index", "policy", "政策指数", "监管指数"],
    "competitor_index": ["competitor_index", "competitor", "竞品指数", "竞争指数"],
}

PUNCT_MAP = str.maketrans({
    "，": ",",
    "；": ";",
    "：": ":",
    "（": "(",
    "）": ")",
})


def _clean_text(text: str) -> str:
    return text.translate(PUNCT_MAP)


def _norm_name(v: str) -> str:
    return re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "", str(v).strip().lower())


def _to_float(v: object) -> float | None:
    if v is None:
        return None
    s = str(v).strip().replace(",", "")
    if not s:
        return None
    m = re.search(r"-?\d+(?:\.\d+)?", s)
    if not m:
        return None
    return float(m.group(0))


def _to_margin(v: object) -> float | None:
    if v is None:
        return None
    s = str(v).strip()
    num = _to_float(s)
    if num is None:
        return None
    if "%" in s or num > 1.5:
        return num / 100.0
    return num


def normalize_dataframe_columns(df: pd.DataFrame) -> Tuple[pd.DataFrame, List[str]]:
    notes: List[str] = []
    mapped: Dict[str, str] = {}

    normalized_alias: Dict[str, List[str]] = {
        k: [_norm_name(a) for a in aliases] for k, aliases in COLUMN_ALIASES.items()
    }

    for col in df.columns:
        ckey = _norm_name(col)
        for canonical, aliases in normalized_alias.items():
            if ckey in aliases and canonical not in mapped:
                mapped[canonical] = col
                break

    renamed = {}
    for canonical, source in mapped.items():
        if source != canonical:
            renamed[source] = canonical
    if renamed:
        df = df.rename(columns=renamed)
        notes.append(f"已自动映射字段: {renamed}")

    if "week" not in df.columns and "date" in df.columns:
        d = pd.to_datetime(df["date"], errors="coerce")
        if d.notna().any():
            order = d.rank(method="dense").astype("Int64")
            df["week"] = order
            notes.append("输入包含日期字段，已自动转换为周序号 week")

    if "gross_margin_rate" in df.columns:
        df["gross_margin_rate"] = df["gross_margin_rate"].map(_to_margin)

    for col in ["quota", "actual_sales", "inventory", "retail_price", "wholesale_price", "retailer_order_index", "policy_index", "competitor_index", "week"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    return df, notes


@dataclass
class ParseTextResult:
    dataframe: pd.DataFrame
    notes: List[str]
    mode: str


def parse_csv_bytes(content: bytes) -> Tuple[pd.DataFrame, List[str]]:
    notes: List[str] = []
    last_ex: Exception | None = None
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
        try:
            df = pd.read_csv(io.BytesIO(content), encoding=enc)
            if enc != "utf-8-sig":
                notes.append(f"CSV 按 {enc} 编码解析成功")
            return df, notes
        except Exception as ex:
            last_ex = ex
    raise ValueError(f"CSV 解析失败: {last_ex}")


def _parse_json_text(text: str) -> pd.DataFrame | None:
    raw = text.strip()
    if not raw:
        return None
    if not (raw.startswith("[") or raw.startswith("{")):
        return None
    try:
        obj = json.loads(raw)
    except Exception:
        return None

    if isinstance(obj, list):
        return pd.DataFrame(obj)
    if isinstance(obj, dict):
        if isinstance(obj.get("rows"), list):
            return pd.DataFrame(obj["rows"])
        return pd.DataFrame([obj])
    return None


def _parse_table_text(text: str) -> pd.DataFrame | None:
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if len(lines) < 2:
        return None

    sample = _clean_text(lines[0])
    if not re.search(r"[,\t|;]", sample):
        return None
    if sample.count(":") >= 2:
        return None

    clean_text = "\n".join(_clean_text(ln) for ln in lines)
    for sep in [None, r"[,\t|;]+"]:
        try:
            if sep is None:
                df = pd.read_csv(io.StringIO(clean_text), sep=None, engine="python")
            else:
                df = pd.read_csv(io.StringIO(clean_text), sep=sep, engine="python")
            if len(df.columns) >= 4 and len(df) > 0:
                return df
        except Exception:
            continue
    return None


def _extract_with_pattern(line: str, keys: List[str]) -> str | None:
    for key in keys:
        p = rf"(?:{re.escape(key)})\s*[:=]\s*([^,;|]+)"
        m = re.search(p, line, flags=re.IGNORECASE)
        if m:
            return m.group(1).strip()
    return None


def _parse_line_rule(line: str) -> dict | None:
    line = _clean_text(line)
    row: dict = {}

    m_week = re.search(r"第?\s*(\d{1,3})\s*周", line)
    if m_week:
        row["week"] = int(m_week.group(1))
    else:
        v = _extract_with_pattern(line, ["week", "周次", "周"])
        if v is not None:
            n = _to_float(v)
            if n is not None:
                row["week"] = int(n)

    row["city"] = _extract_with_pattern(line, ["city", "地市", "城市", "市州"])
    row["district_county"] = _extract_with_pattern(line, ["district_county", "district", "county", "区县", "区/县"])
    row["cigarette_type"] = _extract_with_pattern(line, ["cigarette_type", "sku", "brand", "spec", "品规", "卷烟", "烟名"])

    for key, names in {
        "quota": ["quota", "配额", "计划量", "投放量"],
        "actual_sales": ["actual_sales", "sales", "销量", "销售量", "实际销量", "销售额"],
        "gross_margin_rate": ["gross_margin_rate", "margin", "gross_margin", "毛利率", "毛利"],
        "inventory": ["inventory", "库存", "库存量"],
        "retail_price": ["retail_price", "零售价", "终端价"],
        "wholesale_price": ["wholesale_price", "批发价", "进货价"],
        "retailer_order_index": ["retailer_order_index", "订货意愿", "进货意愿", "订货指数"],
        "policy_index": ["policy_index", "政策指数", "监管指数"],
        "competitor_index": ["competitor_index", "竞品指数", "竞争指数"],
    }.items():
        value = _extract_with_pattern(line, names)
        if value is None:
            continue
        row[key] = _to_margin(value) if key == "gross_margin_rate" else _to_float(value)

    if not row.get("district_county") or not row.get("cigarette_type"):
        tokens = [t.strip() for t in re.split(r"[,\t|;]", line) if t.strip()]
        if len(tokens) >= 7:
            if "week" not in row:
                n = _to_float(tokens[0])
                if n is not None:
                    row["week"] = int(n)
            if "city" not in row and len(tokens) > 1:
                row["city"] = tokens[1]
            if "district_county" not in row and len(tokens) > 2:
                row["district_county"] = tokens[2]
            if "cigarette_type" not in row and len(tokens) > 3:
                row["cigarette_type"] = tokens[3]
            if "quota" not in row and len(tokens) > 4:
                row["quota"] = _to_float(tokens[4])
            if "actual_sales" not in row and len(tokens) > 5:
                row["actual_sales"] = _to_float(tokens[5])
            if "gross_margin_rate" not in row and len(tokens) > 6:
                row["gross_margin_rate"] = _to_margin(tokens[6])

    needed = ["week", "district_county", "cigarette_type", "quota", "actual_sales", "gross_margin_rate"]
    if all(row.get(k) is not None for k in needed):
        return row
    return None


def _parse_with_llm(text: str) -> pd.DataFrame | None:
    prompt = (
        "你是数据解析器。把用户提供的历史卷烟销售文本解析为 JSON。"
        "只输出 JSON，不要解释。"
        "JSON 格式: {\"rows\":[{\"week\":1,\"city\":\"成都\",\"district_county\":\"锦江区\",\"cigarette_type\":\"中华(硬)\",\"quota\":120,\"actual_sales\":110,\"gross_margin_rate\":0.12,\"inventory\":20,\"retail_price\":45,\"wholesale_price\":40,\"retailer_order_index\":0.7,\"policy_index\":0.5,\"competitor_index\":0.4}]}."
        "毛利率统一输出 0 到 1。"
    )
    try:
        client = OpenAICompatClient()
        content = client.chat(
            [{"role": "system", "content": prompt}, {"role": "user", "content": text}],
            temperature=0.0,
            max_tokens=1800,
        )
        obj = extract_json_block(content)
        rows = obj.get("rows") if isinstance(obj, dict) else None
        if isinstance(rows, list) and rows:
            return pd.DataFrame(rows)
    except Exception:
        return None
    return None


def parse_text_to_dataframe(text: str) -> ParseTextResult:
    notes: List[str] = []
    raw = text.strip()
    if not raw:
        raise ValueError("文本内容为空，请粘贴历史数据文本。")

    df = _parse_json_text(raw)
    if df is not None and not df.empty:
        ndf, nnotes = normalize_dataframe_columns(df)
        return ParseTextResult(dataframe=ndf, notes=["文本按 JSON 结构解析"] + nnotes, mode="json")

    df = _parse_table_text(raw)
    if df is not None and not df.empty:
        ndf, nnotes = normalize_dataframe_columns(df)
        return ParseTextResult(dataframe=ndf, notes=["文本按分隔表格解析"] + nnotes, mode="table")

    rows: List[dict] = []
    for ln in raw.splitlines():
        line = ln.strip()
        if not line:
            continue
        row = _parse_line_rule(line)
        if row is not None:
            rows.append(row)

    if len(rows) >= 1:
        df = pd.DataFrame(rows)
        ndf, nnotes = normalize_dataframe_columns(df)
        return ParseTextResult(dataframe=ndf, notes=[f"规则引擎解析文本成功，识别 {len(rows)} 行"] + nnotes, mode="rule")

    llm_df = _parse_with_llm(raw)
    if llm_df is not None and not llm_df.empty:
        ndf, nnotes = normalize_dataframe_columns(llm_df)
        return ParseTextResult(dataframe=ndf, notes=["规则解析不足，已调用 LLM 兜底解析"] + nnotes, mode="llm")

    raise ValueError("文本解析失败。请使用模板字段，或采用“键:值”格式逐行提供。")

