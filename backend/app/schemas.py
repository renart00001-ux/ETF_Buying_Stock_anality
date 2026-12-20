from typing import Optional
from pydantic import BaseModel, Field, field_validator


class PresetFactorItem(BaseModel):
    rank: int
    factor_code: str
    name_zh: str
    avg_exposure_weight: float
    is_core_sector: bool = True


class CoreSectorSummary(BaseModel):
    sector_code: str
    sector_name_zh: str
    avg_weight: float
    latest_weight: float
    max_weight: float


class AssetSearchItem(BaseModel):
    asset_id: str
    asset_type: str
    name_zh: str
    short_name_zh: Optional[str] = None
    company_name: Optional[str] = None
    ticker: Optional[str] = None
    moneydj_id: Optional[str] = None
    last_fetched_month: Optional[str] = None
    total_months: int
    effective_regression_months: int


class AssetDetailResponse(BaseModel):
    asset: AssetSearchItem
    candidates: list[AssetSearchItem] = []
    core_sectors: list[CoreSectorSummary]
    default_selected_factors: list[str]
    preset_factors: list[PresetFactorItem]
    period_start: Optional[str] = None
    period_end: Optional[str] = None


class FactorCatalogItem(BaseModel):
    code: str
    name_zh: str
    category: str
    unit: str
    is_rate: bool
    is_available_60m: bool
    description: str


class RegressionRunRequest(BaseModel):
    asset_id: str = Field(..., min_length=1)
    target_sector: str = Field(default="ALL_TOP")
    factors: list[str] = Field(..., min_length=1, max_length=10)
    include_non_core: bool = Field(default=True)

    @field_validator("factors")
    @classmethod
    def validate_unique_factors(cls, v: list[str]) -> list[str]:
        dedup = []
        for item in v:
            code = item.strip()
            if code and code not in dedup:
                dedup.append(code)
        if not (1 <= len(dedup) <= 10):
            raise ValueError("勾選因子數量必須介於 1 至 10 個之間")
        return dedup


class FactorCoefficientResult(BaseModel):
    factor_code: str
    factor_name_zh: str
    unit: str
    beta: float
    std_beta: float
    std_err: float
    t_stat: float
    p_value: float
    significant: bool
    direction: str  # 'POSITIVE' | 'NEGATIVE'
    vif: float
    vif_warning: bool
    influence_rank: int


class SectorRegressionResult(BaseModel):
    target_sector: str
    target_sector_name_zh: str
    avg_weight_pct: float
    latest_weight_pct: float
    sample_size: int
    period_start: str
    period_end: str
    r2: float
    adj_r2: float
    f_pvalue: Optional[float] = None
    intercept: float
    has_vif_warning: bool
    coefficients: list[FactorCoefficientResult]
    top5_factors: list[str]


class RaceFactorSeries(BaseModel):
    factor_code: str
    name_zh: str
    unit: str
    is_rate: bool
    index_values: list[Optional[float]]
    raw_changes: list[Optional[float]]
    raw_levels: list[Optional[float]]


class SectorWeightTimeline(BaseModel):
    sector_code: str
    sector_name_zh: str
    weights_pct: list[float]
    active_delta_w: list[Optional[float]]
    raw_delta_w: list[Optional[float]]


class RaceChartPayload(BaseModel):
    months: list[str]
    asset_id: str
    asset_name_zh: str
    asset_index_values: list[float]
    asset_monthly_returns: list[Optional[float]]
    factors: dict[str, RaceFactorSeries]
    sector_timelines: dict[str, SectorWeightTimeline]


class RegressionRunResponse(BaseModel):
    asset_id: str
    asset_name_zh: str
    asset_type: str
    regression_mode: str = "ACTIVE_DELTA_W_LAG1_HAC_OLS"
    hac_maxlags: int = 3
    sector_results: list[SectorRegressionResult]
    race_chart: RaceChartPayload
