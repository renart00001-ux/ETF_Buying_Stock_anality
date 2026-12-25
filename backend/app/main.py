import threading
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from .config import ALLOWED_ORIGINS
from .database import Base, engine, get_db, is_sqlite
from .models import AssetMaster, MacroAndSectors, PresetFactors, SectorWeightsMonthly
from .regression import run_sector_attribution_regression
from .schemas import (
    AssetDetailResponse,
    AssetSearchItem,
    CoreSectorSummary,
    FactorCatalogItem,
    PresetFactorItem,
    RegressionRunRequest,
    RegressionRunResponse,
)
from .sectors import SECTOR_CATALOG, get_all_factor_catalog, get_sector_name_zh

if is_sqlite:
    Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="台股基金／ETF 歷史板塊歸因與動態賽跑分析 API",
    version="1.0.0",
    description="Phase 1 V1 MVP — Lag-1 HAC OLS Sector Attribution & Dynamic Race Engine",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Per-asset lock to prevent duplicate concurrent refreshes
_asset_locks_guard = threading.Lock()
_asset_locks: dict[str, threading.Lock] = {}


def _get_asset_lock(asset_id: str) -> threading.Lock:
    with _asset_locks_guard:
        if asset_id not in _asset_locks:
            _asset_locks[asset_id] = threading.Lock()
        return _asset_locks[asset_id]


def _to_asset_item(a: AssetMaster) -> AssetSearchItem:
    eff = max(0, (a.total_months or 0) - 1)
    return AssetSearchItem(
        asset_id=a.asset_id,
        asset_type=a.asset_type,
        name_zh=a.name_zh,
        short_name_zh=a.short_name_zh,
        company_name=a.company_name,
        ticker=a.ticker,
        moneydj_id=a.moneydj_id,
        last_fetched_month=a.last_fetched_month,
        total_months=a.total_months or 0,
        effective_regression_months=eff,
    )


def _build_asset_detail(db: Session, asset: AssetMaster, candidates: list[AssetMaster]) -> AssetDetailResponse:
    lock = _get_asset_lock(asset.asset_id)
    with lock:
        catalog = get_all_factor_catalog()
        sw_rows = (
            db.query(SectorWeightsMonthly)
            .filter(SectorWeightsMonthly.asset_id == asset.asset_id)
            .order_by(SectorWeightsMonthly.month.asc())
            .all()
        )
        months = sorted({r.month for r in sw_rows})
        n_months = max(1, len(months))

        # Compute core sector exposure summary
        by_sec: dict[str, list[tuple[str, float]]] = {}
        for r in sw_rows:
            by_sec.setdefault(r.sector_code, []).append((r.month, r.total_weight))

        latest_m = months[-1] if months else ""
        sec_summaries: list[CoreSectorSummary] = []
        for sc, pairs in by_sec.items():
            if sc == "NON_CORE":
                continue
            avg_w = sum(w for _, w in pairs) / n_months
            max_w = max((w for _, w in pairs), default=0.0)
            lat_w = next((w for m, w in reversed(pairs) if m == latest_m), 0.0)
            if avg_w >= 0.25 or max_w >= 1.5:
                sec_summaries.append(
                    CoreSectorSummary(
                        sector_code=sc,
                        sector_name_zh=get_sector_name_zh(sc),
                        avg_weight=round(avg_w, 2),
                        latest_weight=round(lat_w, 2),
                        max_weight=round(max_w, 2),
                    )
                )
        sec_summaries.sort(key=lambda x: x.avg_weight, reverse=True)
        top_core = sec_summaries[:5]

        presets_db = (
            db.query(PresetFactors)
            .filter(PresetFactors.asset_id == asset.asset_id)
            .order_by(PresetFactors.rank.asc())
            .all()
        )
        preset_items: list[PresetFactorItem] = []
        for p in presets_db:
            meta = catalog.get(p.factor_code)
            if meta:
                preset_items.append(
                    PresetFactorItem(
                        rank=p.rank,
                        factor_code=p.factor_code,
                        name_zh=meta["name_zh"],
                        avg_exposure_weight=round(p.avg_exposure_weight, 2),
                        is_core_sector=p.factor_code.startswith("SEC_"),
                    )
                )

        # Smart 6~8 default selected factors (Top 3~4 core 60m sector indices + TW10Y_BPS + SOX_RET + USD_TWD_RET + DXY_RET)
        # Note: Avoid selecting TAIEX_RET + ELEC_ALL simultaneously with SEMI/COMP_PERIPH by default to keep initial VIF healthy!
        default_factors: list[str] = []
        for p in preset_items[:4]:
            f_meta = catalog.get(p.factor_code)
            if f_meta and f_meta["is_available_60m"] and p.factor_code != "SEC_ELEC_ALL":
                default_factors.append(p.factor_code)

        has_semi_or_tech = any(
            fc in ("SEC_SEMI", "SEC_COMP_PERIPH", "SEC_ELEC_PARTS", "SEC_OPTO") for fc in default_factors
        )
        macro_defaults = ["TW10Y_BPS"]
        if has_semi_or_tech:
            macro_defaults.extend(["SOX_RET", "USD_TWD_RET", "DXY_RET"])
        else:
            macro_defaults.extend(["TAIEX_RET", "US_IDX_RET", "USD_TWD_RET", "DXY_RET"])

        for mf in macro_defaults:
            if mf not in default_factors and len(default_factors) < 8:
                default_factors.append(mf)

        # Ensure at least 6 default factors
        for backup_f in ["TAIEX_RET", "US_IDX_RET", "SOX_RET", "USD_TWD_RET"]:
            if len(default_factors) >= 6:
                break
            if backup_f not in default_factors:
                default_factors.append(backup_f)

        period_start = months[1] if len(months) >= 2 else (months[0] if months else None)
        period_end = months[-1] if months else None

        return AssetDetailResponse(
            asset=_to_asset_item(asset),
            candidates=[_to_asset_item(c) for c in candidates[:12]],
            core_sectors=top_core,
            default_selected_factors=default_factors,
            preset_factors=preset_items,
            period_start=period_start,
            period_end=period_end,
        )


@app.get("/api/health")
def health_check(db: Session = Depends(get_db)):
    asset_count = db.query(func.count(AssetMaster.asset_id)).scalar() or 0
    latest_macro = db.query(func.max(MacroAndSectors.month)).scalar()
    return {
        "status": "ok",
        "seeded_assets": asset_count,
        "latest_macro_month": latest_macro,
    }


@app.get("/api/factors", response_model=list[FactorCatalogItem])
def list_factor_catalog():
    catalog = get_all_factor_catalog()
    return [FactorCatalogItem(**meta) for meta in catalog.values()]


@app.get("/api/assets/list", response_model=list[AssetSearchItem])
def list_popular_assets(
    asset_type: str = Query(default="ALL"),
    limit: int = Query(default=50, ge=1, le=300),
    db: Session = Depends(get_db),
):
    q = db.query(AssetMaster)
    if asset_type in ("FUND", "ETF"):
        q = q.filter(AssetMaster.asset_type == asset_type)
    rows = q.order_by(AssetMaster.total_months.desc(), AssetMaster.asset_id.asc()).limit(limit).all()
    return [_to_asset_item(r) for r in rows]


@app.get("/api/assets/search", response_model=AssetDetailResponse)
def search_assets(
    q: str = Query(..., min_length=1, description="基金／ETF 中文名稱或代碼（如 ACCY14、國泰小龍、0050）"),
    db: Session = Depends(get_db),
):
    keyword = q.strip()
    if not keyword:
        raise HTTPException(status_code=400, detail="請輸入搜尋關鍵字或代碼")

    kw_upper = keyword.upper()
    kw_norm = keyword.replace("臺灣", "台灣")

    # 1. Exact code match priority (asset_id, ticker, moneydj_id, sitca_fund_id)
    exact = (
        db.query(AssetMaster)
        .filter(
            or_(
                func.upper(AssetMaster.asset_id) == kw_upper,
                func.upper(AssetMaster.ticker) == kw_upper,
                func.upper(AssetMaster.moneydj_id) == kw_upper,
                func.upper(AssetMaster.sitca_fund_id) == kw_upper,
                AssetMaster.name_zh == keyword,
                AssetMaster.short_name_zh == keyword,
            )
        )
        .first()
    )

    # 2. Fuzzy match across codes and Chinese names (handling 台/臺 interchangeability)
    like_pat = f"%{keyword}%"
    like_norm = f"%{kw_norm}%"
    like_tai = f"%{keyword.replace('台', '臺')}%"

    candidates = (
        db.query(AssetMaster)
        .filter(
            or_(
                AssetMaster.asset_id.ilike(like_pat),
                AssetMaster.ticker.ilike(like_pat),
                AssetMaster.moneydj_id.ilike(like_pat),
                AssetMaster.name_zh.ilike(like_pat),
                AssetMaster.name_zh.ilike(like_norm),
                AssetMaster.name_zh.ilike(like_tai),
                AssetMaster.short_name_zh.ilike(like_pat),
                AssetMaster.short_name_zh.ilike(like_norm),
                AssetMaster.sitca_fund_name.ilike(like_norm),
            )
        )
        .order_by(AssetMaster.total_months.desc(), AssetMaster.asset_id.asc())
        .limit(15)
        .all()
    )

    primary = exact or (candidates[0] if candidates else None)
    if not primary:
        raise HTTPException(
            status_code=404,
            detail="查無此基金／ETF，請確認名稱或代碼是否正確",
        )

    if exact and all(c.asset_id != exact.asset_id for c in candidates):
        candidates = [exact] + candidates

    return _build_asset_detail(db, primary, candidates)


@app.post("/api/regression/run", response_model=RegressionRunResponse)
def run_regression_endpoint(
    payload: RegressionRunRequest,
    db: Session = Depends(get_db),
):
    try:
        return run_sector_attribution_regression(db, payload)
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
