from typing import Dict, List, Optional

from pydantic import BaseModel, Field


class RecommendationItem(BaseModel):
    district_county: str = Field(..., description="区县名称")
    cigarette_type: str = Field(..., description="卷烟品规")
    recommended_quota: int = Field(..., description="建议下周配额")
    expected_margin_rate: float = Field(..., description="预计毛利率(0-1)")
    confidence: float = Field(..., description="置信度(0-1)")
    strategy_tags: List[str] = Field(default_factory=list, description="策略标签")
    explanation: str = Field(..., description="策略说明")


class RecommendationResponse(BaseModel):
    province: str = "四川省"
    total_rows: int
    generated_at: str
    assumptions: List[str]
    items: List[RecommendationItem]


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str


class JsonInputRow(BaseModel):
    week: int
    district_county: str
    cigarette_type: str
    quota: float
    actual_sales: float
    gross_margin_rate: float
    city: Optional[str] = None
    inventory: Optional[float] = None
    retail_price: Optional[float] = None
    wholesale_price: Optional[float] = None
    retailer_order_index: Optional[float] = None
    policy_index: Optional[float] = None
    competitor_index: Optional[float] = None


class JsonRecommendationRequest(BaseModel):
    rows: List[JsonInputRow]


class ExecutionSummary(BaseModel):
    baseline_total_quota: float
    recommended_total_quota: float
    quota_change_pct: float
    baseline_profit: float
    expected_profit: float
    profit_change_pct: float
    action_mix: Dict[str, int]


class ExecutionFiles(BaseModel):
    top10_by_county: str
    sku_profit_delta: str
    onepager_actions: str
    city_summary: str
    brief: str
    source_data: Optional[str] = None


class CityPreviewRow(BaseModel):
    city: str
    action: str
    profit_delta_pct: float
    quota_change_pct: float


class SkuPreviewRow(BaseModel):
    cigarette_type: str
    profit_delta: float
    profit_delta_pct: float
    quota_change_pct: float


class ExecutionPreview(BaseModel):
    city_top: List[CityPreviewRow]
    sku_top: List[SkuPreviewRow]


class ExecutionReportResponse(BaseModel):
    generated_at: str
    summary: ExecutionSummary
    files: ExecutionFiles
    preview: ExecutionPreview


class AgentDefinition(BaseModel):
    id: str
    name: str
    goal: str


class AgentTrace(BaseModel):
    time: str
    agent: str
    content: str


class AgentCollaborationResponse(BaseModel):
    generated_at: str
    agents: List[AgentDefinition]
    traces: List[AgentTrace]
    final_strategy: Dict[str, List[str]]
    consensus_score: float
    conflict_points: List[str]

class TextInputRequest(BaseModel):
    text: str = Field(..., description="历史数据文本")
