from __future__ import annotations

import io
import json
import shutil
from datetime import datetime
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from app.agent_collaboration import AgentCollaborationEngine
from app.agents.segment_config import clear_segment_config_cache
from app.data.build_mock_history import generate_history
from app.execution_report import ExecutionReportBuilder
from app.input_parser import normalize_dataframe_columns, parse_csv_bytes, parse_text_to_dataframe
from app.schemas import (
    AgentCollaborationResponse,
    AgentDefinition,
    AgentTrace,
    CityPreviewRow,
    ExecutionFiles,
    ExecutionPreview,
    ExecutionReportResponse,
    ExecutionSummary,
    HealthResponse,
    JsonRecommendationRequest,
    RecommendationResponse,
    SkuPreviewRow,
    TextInputRequest,
)
from app.services import MultiAgentQuotaPlanner


app = FastAPI(
    title="Sichuan Tobacco Weekly Quota Planner",
    version="1.5.0",
    description="多智能体卷烟配额与毛利率预测系统",
)

app.mount("/static", StaticFiles(directory="app/static"), name="static")
planner = MultiAgentQuotaPlanner()
report_builder = ExecutionReportBuilder()
collab_engine = AgentCollaborationEngine()

CONFIG_DIR = Path("app/config")
PRESET_DIR = CONFIG_DIR / "presets"
TARGET_CONFIG = CONFIG_DIR / "segment_params.json"
REPORT_DIR = Path("app/static/reports")
REPORT_DIR.mkdir(parents=True, exist_ok=True)


def _apply_preset_internal(preset_name: str) -> None:
    src = PRESET_DIR / f"{preset_name}.json"
    if not src.exists():
        raise HTTPException(status_code=404, detail=f"预设不存在: {preset_name}")

    backup = CONFIG_DIR / "segment_params.backup.json"
    if TARGET_CONFIG.exists():
        shutil.copyfile(TARGET_CONFIG, backup)

    shutil.copyfile(src, TARGET_CONFIG)
    clear_segment_config_cache()


def _report_response(built: dict) -> ExecutionReportResponse:
    return ExecutionReportResponse(
        generated_at=datetime.now().isoformat(timespec="seconds"),
        summary=ExecutionSummary(**built["summary"]),
        files=ExecutionFiles(**built["files"]),
        preview=ExecutionPreview(
            city_top=[CityPreviewRow(**x) for x in built["preview"]["city_top"]],
            sku_top=[SkuPreviewRow(**x) for x in built["preview"]["sku_top"]],
        ),
    )


def _run_recommendation(df: pd.DataFrame, source_notes: list[str] | None = None) -> RecommendationResponse:
    try:
        rec = planner.run(df)
        if source_notes:
            rec.assumptions = list(source_notes) + list(rec.assumptions)
        return rec
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex)) from ex


def _read_csv_upload(content: bytes) -> tuple[pd.DataFrame, list[str]]:
    try:
        df, notes = parse_csv_bytes(content)
        ndf, normalize_notes = normalize_dataframe_columns(df)
        return ndf, notes + normalize_notes
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex)) from ex


def _parse_text_payload(text: str) -> tuple[pd.DataFrame, list[str]]:
    try:
        parsed = parse_text_to_dataframe(text)
        return parsed.dataframe, parsed.notes
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex)) from ex


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    with open("app/static/index.html", "r", encoding="utf-8") as f:
        return f.read()


@app.get("/api/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok", service="quota-planner", version="1.5.0")


@app.get("/api/config/presets")
def list_presets() -> dict:
    if not PRESET_DIR.exists():
        return {"available": [], "current": None}

    files = sorted([p.stem for p in PRESET_DIR.glob("*.json")])
    current = None
    if TARGET_CONFIG.exists():
        try:
            target = json.loads(TARGET_CONFIG.read_text(encoding="utf-8-sig"))
            for name in files:
                content = json.loads((PRESET_DIR / f"{name}.json").read_text(encoding="utf-8-sig"))
                if content == target:
                    current = name
                    break
        except Exception:
            current = None

    return {"available": files, "current": current}


@app.post("/api/config/preset/{preset_name}")
def apply_preset(preset_name: str) -> dict:
    _apply_preset_internal(preset_name)
    return {"status": "ok", "applied": preset_name}


@app.post("/api/recommendations/upload", response_model=RecommendationResponse)
async def recommendations_upload(file: UploadFile = File(...)) -> RecommendationResponse:
    if not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="请上传 CSV 文件。")

    content = await file.read()
    df, notes = _read_csv_upload(content)
    return _run_recommendation(df, notes)


@app.post("/api/recommendations/text", response_model=RecommendationResponse)
def recommendations_text(req: TextInputRequest) -> RecommendationResponse:
    df, notes = _parse_text_payload(req.text)
    return _run_recommendation(df, notes)


@app.post("/api/recommendations/json", response_model=RecommendationResponse)
def recommendations_json(req: JsonRecommendationRequest) -> RecommendationResponse:
    df = pd.DataFrame([r.model_dump() for r in req.rows])
    df, notes = normalize_dataframe_columns(df)
    return _run_recommendation(df, notes)


@app.post("/api/execution/report", response_model=ExecutionReportResponse)
async def execution_report(file: UploadFile = File(...)) -> ExecutionReportResponse:
    if not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="请上传 CSV 文件。")

    content = await file.read()
    df, _ = _read_csv_upload(content)

    recommendation = _run_recommendation(df)
    built = report_builder.build(df, recommendation)
    return _report_response(built)


@app.post("/api/execution/report/text", response_model=ExecutionReportResponse)
def execution_report_text(req: TextInputRequest) -> ExecutionReportResponse:
    df, _ = _parse_text_payload(req.text)
    recommendation = _run_recommendation(df)
    built = report_builder.build(df, recommendation)
    return _report_response(built)


@app.post("/api/fabricate/report", response_model=ExecutionReportResponse)
def fabricate_report(
    weeks: int = Query(default=30, ge=12, le=104),
    seed: int = Query(default=20260302, ge=1),
    preset: str = Query(default="profit_first"),
) -> ExecutionReportResponse:
    _apply_preset_internal(preset)

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{stamp}_fabricated_{weeks}w_seed{seed}.csv"
    out = REPORT_DIR / filename
    generate_history(out, weeks=weeks, seed=seed)

    df = pd.read_csv(out, encoding="utf-8-sig")
    recommendation = planner.run(df)
    built = report_builder.build(df, recommendation, source_data_url=f"/static/reports/{filename}")
    return _report_response(built)


@app.post("/api/agents/collaboration", response_model=AgentCollaborationResponse)
async def agents_collaboration(file: UploadFile = File(...)) -> AgentCollaborationResponse:
    if not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="请上传 CSV 文件。")

    content = await file.read()
    df, _ = _read_csv_upload(content)
    recommendation = _run_recommendation(df)
    result = collab_engine.run(df, recommendation)
    return AgentCollaborationResponse(
        generated_at=datetime.now().isoformat(timespec="seconds"),
        agents=[AgentDefinition(**x) for x in result["agents"]],
        traces=[AgentTrace(**x) for x in result["traces"]],
        final_strategy=result["final_strategy"],
        consensus_score=float(result.get("consensus_score", 0.0)),
        conflict_points=[str(x) for x in result.get("conflict_points", [])],
    )


@app.post("/api/agents/collaboration/text", response_model=AgentCollaborationResponse)
def agents_collaboration_text(req: TextInputRequest) -> AgentCollaborationResponse:
    df, _ = _parse_text_payload(req.text)
    recommendation = _run_recommendation(df)
    result = collab_engine.run(df, recommendation)
    return AgentCollaborationResponse(
        generated_at=datetime.now().isoformat(timespec="seconds"),
        agents=[AgentDefinition(**x) for x in result["agents"]],
        traces=[AgentTrace(**x) for x in result["traces"]],
        final_strategy=result["final_strategy"],
        consensus_score=float(result.get("consensus_score", 0.0)),
        conflict_points=[str(x) for x in result.get("conflict_points", [])],
    )


@app.post("/api/text/parse")
def parse_text_preview(req: TextInputRequest) -> dict:
    df, notes = _parse_text_payload(req.text)
    return {
        "rows": int(len(df)),
        "columns": list(df.columns),
        "notes": notes,
        "sample": df.head(5).to_dict(orient="records"),
    }
