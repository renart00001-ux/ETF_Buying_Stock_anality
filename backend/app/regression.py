"""
Econometric Engine:
- Target Y: Drift-adjusted Active Sector Weight Change (pp):
    ΔW_active(s, t) = W(s, t) - W(s, t-1) * ((1 + R(s, t)) / (1 + R(f, t)))
- Predictors X: Lag-1 (month t-1) macro / global / TWSE sector return factors
- Estimator: OLS with Newey-West HAC robust standard errors (cov_type='HAC', maxlags=3)
- Diagnostics: VIF computed WITH intercept column ('const'); vif_warning when VIF > 5.0
- Ranking: Sorted by |standardized_beta| descending so cross-unit factors (bps vs %) compare fairly.
"""
import math
from typing import Optional

import numpy as np
import pandas as pd
import statsmodels.api as sm
from sqlalchemy.orm import Session
from statsmodels.stats.outliers_influence import variance_inflation_factor

from .models import (
    AssetMaster,
    AssetPerformanceMonthly,
    MacroAndSectors,
    PresetFactors,
    SectorWeightsMonthly,
)
from .schemas import (
    FactorCoefficientResult,
    RaceChartPayload,
    RaceFactorSeries,
    RegressionRunRequest,
    RegressionRunResponse,
    SectorRegressionResult,
    SectorWeightTimeline,
)
from .sectors import get_all_factor_catalog, get_sector_name_zh


def _extract_factor_value(macro_row: MacroAndSectors, factor_code: str) -> tuple[Optional[float], Optional[float]]:
    """Returns (monthly_change_or_return, raw_level_or_close) for a factor in a given month."""
    if factor_code == "TW10Y_BPS":
        return macro_row.tw10y_bps, macro_row.tw10y_yield
    if factor_code == "TW_DEPOSIT_1Y_BPS":
        return macro_row.tw_deposit_1y_bps, macro_row.tw_deposit_1y
    if factor_code == "TAIEX_RET":
        return macro_row.taiex_ret, macro_row.taiex_close
    if factor_code == "SOX_RET":
        return macro_row.sox_ret, macro_row.sox_close
    if factor_code == "US_IDX_RET":
        return macro_row.us_idx_ret, macro_row.us_idx_close
    if factor_code == "DXY_RET":
        return macro_row.dxy_ret, macro_row.dxy_close
    if factor_code == "USD_TWD_RET":
        return macro_row.usd_twd_ret, macro_row.usd_twd_close
    if factor_code == "VIX_RET":
        return macro_row.vix_ret, macro_row.vix_close
    if factor_code.startswith("SEC_"):
        sec_code = factor_code[4:]
        ret = (macro_row.sector_returns or {}).get(sec_code)
        cls = (macro_row.sector_closes or {}).get(sec_code)
        return ret, cls
    return None, None


def _safe_float(val, digits: int = 6) -> float:
    if val is None or (isinstance(val, float) and (math.isnan(val) or math.isinf(val))):
        return 0.0
    return round(float(val), digits)


def _compute_vif_map(X_df: pd.DataFrame) -> dict[str, float]:
    """Computes centered VIF by including a constant intercept column."""
    cols = list(X_df.columns)
    if len(cols) <= 1:
        return {c: 1.0 for c in cols}

    X_const = sm.add_constant(X_df, has_constant="add")
    mat = X_const.values.astype(float)
    const_cols = list(X_const.columns)
    vif_map: dict[str, float] = {}
    for col in cols:
        idx = const_cols.index(col)
        col_std = float(np.std(mat[:, idx]))
        if col_std < 1e-12:
            vif_map[col] = 1.0
            continue
        try:
            v = float(variance_inflation_factor(mat, idx))
            if math.isnan(v) or math.isinf(v):
                v = 999.99
        except Exception:
            v = 999.99
        vif_map[col] = round(min(v, 999.99), 2)
    return vif_map


def run_sector_attribution_regression(db: Session, req: RegressionRunRequest) -> RegressionRunResponse:
    asset = db.query(AssetMaster).filter(AssetMaster.asset_id == req.asset_id).first()
    if not asset:
        raise LookupError(f"查無標的代碼：{req.asset_id}")

    catalog = get_all_factor_catalog()
    unknown_factors = [f for f in req.factors if f not in catalog]
    if unknown_factors:
        raise ValueError(f"包含未知的因子代碼：{', '.join(unknown_factors)}")

    # Load all sector weights for this asset
    sw_rows = (
        db.query(SectorWeightsMonthly)
        .filter(SectorWeightsMonthly.asset_id == asset.asset_id)
        .order_by(SectorWeightsMonthly.month.asc())
        .all()
    )
    if not sw_rows:
        raise ValueError(f"標的 {asset.name_zh} 尚無歷史持股聚合資料")

    asset_months = sorted({r.month for r in sw_rows})
    if len(asset_months) < 6:
        raise ValueError(f"標的 {asset.name_zh} 歷史月份不足 ({len(asset_months)} 個月)，無法執行 OLS 迴歸")

    # Determine target sectors to analyze
    presets = (
        db.query(PresetFactors)
        .filter(PresetFactors.asset_id == asset.asset_id)
        .order_by(PresetFactors.rank.asc())
        .all()
    )
    core_sector_codes = [
        p.factor_code[4:] if p.factor_code.startswith("SEC_") else p.factor_code
        for p in presets
        if p.factor_code.startswith("SEC_")
    ][:5]

    if not core_sector_codes:
        # Fallback: compute top sectors by average weight dynamically
        sec_totals: dict[str, float] = {}
        for r in sw_rows:
            if r.sector_code != "NON_CORE":
                sec_totals[r.sector_code] = sec_totals.get(r.sector_code, 0.0) + r.total_weight
        core_sector_codes = [
            k for k, _ in sorted(sec_totals.items(), key=lambda kv: kv[1], reverse=True)[:4]
        ]

    if req.target_sector == "ALL_TOP":
        target_sectors = list(core_sector_codes)
        if req.include_non_core:
            has_non_core = any(r.sector_code == "NON_CORE" and r.total_weight > 0 for r in sw_rows)
            if has_non_core and "NON_CORE" not in target_sectors:
                target_sectors.append("NON_CORE")
    else:
        sec = req.target_sector[4:] if req.target_sector.startswith("SEC_") else req.target_sector
        target_sectors = [sec]

    # Load macro & sector factor rows across needed months (including t-1 before asset_months[0])
    macro_rows = db.query(MacroAndSectors).order_by(MacroAndSectors.month.asc()).all()
    macro_by_month = {m.month: m for m in macro_rows}
    all_macro_months = [m.month for m in macro_rows]

    # Map each month t -> previous month t-1
    prev_month_map: dict[str, str] = {}
    for idx in range(1, len(all_macro_months)):
        prev_month_map[all_macro_months[idx]] = all_macro_months[idx - 1]

    # Organize sector weights into fast lookup: {(sector_code, month): row}
    sw_lookup: dict[tuple[str, str], SectorWeightsMonthly] = {
        (r.sector_code, r.month): r for r in sw_rows
    }

    # Build NON_CORE timeline on the fly if not pre-stored
    core_set = set(core_sector_codes)
    non_core_by_month: dict[str, dict[str, Optional[float]]] = {}
    perf_rows = (
        db.query(AssetPerformanceMonthly)
        .filter(AssetPerformanceMonthly.asset_id == asset.asset_id)
        .order_by(AssetPerformanceMonthly.month.asc())
        .all()
    )
    perf_by_month = {p.month: p for p in perf_rows}

    for i, m in enumerate(asset_months):
        non_core_w = sum(
            r.total_weight for r in sw_rows if r.month == m and r.sector_code not in core_set and r.sector_code != "NON_CORE"
        )
        if i == 0:
            non_core_by_month[m] = {"w": round(non_core_w, 4), "delta_w": None, "raw_delta_w": None}
        else:
            prev_m = asset_months[i - 1]
            prev_w = non_core_by_month[prev_m]["w"] or 0.0
            raw_dw = non_core_w - prev_w
            m_macro = macro_by_month.get(m)
            r_mkt = ((m_macro.taiex_ret or 0.0) / 100.0) if m_macro else 0.0
            p_row = perf_by_month.get(m)
            r_fund = ((p_row.monthly_return_pct if (p_row and p_row.monthly_return_pct is not None) else (m_macro.taiex_ret if m_macro else 0.0)) or 0.0) / 100.0
            denom = (1.0 + r_fund) if abs(1.0 + r_fund) > 1e-6 else 1.0
            drifted_prev = prev_w * ((1.0 + r_mkt) / denom)
            act_dw = non_core_w - drifted_prev
            non_core_by_month[m] = {
                "w": round(non_core_w, 4),
                "delta_w": round(act_dw, 4),
                "raw_delta_w": round(raw_dw, 4),
            }

    # Run Lag-1 HAC OLS for each target sector
    sector_results: list[SectorRegressionResult] = []
    all_needed_race_factors = set(req.factors)

    for sec_code in target_sectors:
        records = []
        weights_for_avg = []
        for i, m in enumerate(asset_months):
            if sec_code == "NON_CORE":
                info = non_core_by_month[m]
                w_val = info["w"] or 0.0
                y_val = info["delta_w"]
            else:
                sw_item = sw_lookup.get((sec_code, m))
                w_val = sw_item.total_weight if sw_item else 0.0
                y_val = sw_item.delta_w if sw_item else None
                # If month i > 0 and sector wasn't in table (0% both months), delta_w is 0.0
                if i > 0 and sw_item is None:
                    prev_sw = sw_lookup.get((sec_code, asset_months[i - 1]))
                    if prev_sw is None:
                        y_val = 0.0

            weights_for_avg.append(w_val)
            if i == 0 or y_val is None:
                continue

            lag_m = prev_month_map.get(m)
            if not lag_m or lag_m not in macro_by_month:
                continue
            lag_macro = macro_by_month[lag_m]

            row_dict: dict[str, float] = {"month": m, "y": float(y_val)}
            missing_x = False
            for f_code in req.factors:
                f_val, _ = _extract_factor_value(lag_macro, f_code)
                if f_val is None or (isinstance(f_val, float) and math.isnan(f_val)):
                    missing_x = True
                    break
                row_dict[f_code] = float(f_val)

            if not missing_x:
                records.append(row_dict)

        if len(records) < max(6, len(req.factors) + 2):
            continue

        df = pd.DataFrame(records)
        y_series = df["y"].astype(float)
        X_df = df[req.factors].astype(float)
        vif_map = _compute_vif_map(X_df)

        X_const = sm.add_constant(X_df, has_constant="add")
        maxlags = min(3, max(1, len(df) // 6))

        y_std = float(y_series.std(ddof=1))
        if y_std < 1e-12:
            # Degenerate zero-movement sector
            coeffs = [
                FactorCoefficientResult(
                    factor_code=fc,
                    factor_name_zh=catalog[fc]["name_zh"],
                    unit=catalog[fc]["unit"],
                    beta=0.0,
                    std_beta=0.0,
                    std_err=0.0,
                    t_stat=0.0,
                    p_value=1.0,
                    significant=False,
                    direction="POSITIVE",
                    vif=vif_map.get(fc, 1.0),
                    vif_warning=vif_map.get(fc, 1.0) > 5.0,
                    influence_rank=idx_r + 1,
                )
                for idx_r, fc in enumerate(req.factors)
            ]
            sector_results.append(
                SectorRegressionResult(
                    target_sector=sec_code,
                    target_sector_name_zh=get_sector_name_zh(sec_code),
                    avg_weight_pct=round(float(np.mean(weights_for_avg)), 2),
                    latest_weight_pct=round(float(weights_for_avg[-1]), 2),
                    sample_size=len(df),
                    period_start=str(df["month"].iloc[0]),
                    period_end=str(df["month"].iloc[-1]),
                    r2=0.0,
                    adj_r2=0.0,
                    f_pvalue=1.0,
                    intercept=0.0,
                    has_vif_warning=any(v > 5.0 for v in vif_map.values()),
                    coefficients=coeffs,
                    top5_factors=[c.factor_code for c in coeffs[:5]],
                )
            )
            continue

        ols_res = sm.OLS(y_series, X_const).fit(cov_type="HAC", cov_kwds={"maxlags": maxlags})

        raw_coeffs = []
        for fc in req.factors:
            beta_val = float(ols_res.params.get(fc, 0.0))
            se_val = float(ols_res.bse.get(fc, 0.0))
            t_val = float(ols_res.tvalues.get(fc, 0.0))
            p_val = float(ols_res.pvalues.get(fc, 1.0))
            x_std = float(X_df[fc].std(ddof=1))
            std_beta = (beta_val * (x_std / y_std)) if y_std > 1e-12 else 0.0
            vif_v = vif_map.get(fc, 1.0)
            raw_coeffs.append({
                "factor_code": fc,
                "factor_name_zh": catalog[fc]["name_zh"],
                "unit": catalog[fc]["unit"],
                "beta": _safe_float(beta_val, 4),
                "std_beta": _safe_float(std_beta, 4),
                "std_err": _safe_float(se_val, 4),
                "t_stat": _safe_float(t_val, 3),
                "p_value": _safe_float(p_val, 4),
                "significant": bool(not math.isnan(p_val) and p_val < 0.05),
                "direction": "NEGATIVE" if beta_val < 0 else "POSITIVE",
                "vif": vif_v,
                "vif_warning": vif_v > 5.0,
            })

        # Sort by |std_beta| descending (tie-break by |t_stat|)
        raw_coeffs.sort(key=lambda c: (abs(c["std_beta"]), abs(c["t_stat"])), reverse=True)
        coeff_objs = [
            FactorCoefficientResult(**c, influence_rank=idx_r + 1)
            for idx_r, c in enumerate(raw_coeffs)
        ]
        top5 = [c.factor_code for c in coeff_objs[:5]]
        all_needed_race_factors.update(top5)

        f_pval = getattr(ols_res, "f_pvalue", None)
        sector_results.append(
            SectorRegressionResult(
                target_sector=sec_code,
                target_sector_name_zh=get_sector_name_zh(sec_code),
                avg_weight_pct=round(float(np.mean(weights_for_avg)), 2),
                latest_weight_pct=round(float(weights_for_avg[-1]), 2),
                sample_size=len(df),
                period_start=str(df["month"].iloc[0]),
                period_end=str(df["month"].iloc[-1]),
                r2=_safe_float(ols_res.rsquared, 4),
                adj_r2=_safe_float(ols_res.rsquared_adj, 4),
                f_pvalue=_safe_float(f_pval, 4) if f_pval is not None and not math.isnan(float(f_pval)) else None,
                intercept=_safe_float(ols_res.params.get("const", 0.0), 4),
                has_vif_warning=any(c.vif_warning for c in coeff_objs),
                coefficients=coeff_objs,
                top5_factors=top5,
            )
        )

    if not sector_results:
        raise ValueError("所選因子於目標期間內有效重疊樣本不足，請取消勾選未滿 60 個月之新編類股指數後重試。")

    # Build Race Chart Payload across `asset_months` (e.g. 2021-11 ~ 2026-11 = 61 points)
    asset_index_vals: list[float] = []
    asset_rets: list[Optional[float]] = []
    cur_idx = 100.0
    for i, m in enumerate(asset_months):
        p = perf_by_month.get(m)
        m_ret = p.monthly_return_pct if p else None
        if i == 0:
            asset_index_vals.append(100.0)
            asset_rets.append(round(m_ret, 2) if m_ret is not None else None)
        else:
            r_pct = m_ret if m_ret is not None else 0.0
            cur_idx = cur_idx * (1.0 + r_pct / 100.0)
            asset_index_vals.append(round(cur_idx, 4))
            asset_rets.append(round(r_pct, 2))

    factor_series_map: dict[str, RaceFactorSeries] = {}
    for fc in sorted(all_needed_race_factors):
        f_meta = catalog[fc]
        idx_list: list[Optional[float]] = []
        chg_list: list[Optional[float]] = []
        lvl_list: list[Optional[float]] = []
        running = 100.0
        started = False

        for i, m in enumerate(asset_months):
            m_row = macro_by_month.get(m)
            if not m_row:
                idx_list.append(None)
                chg_list.append(None)
                lvl_list.append(None)
                continue

            chg, lvl = _extract_factor_value(m_row, fc)
            chg_list.append(round(chg, 4) if chg is not None else None)
            lvl_list.append(round(lvl, 4) if lvl is not None else None)

            if f_meta["is_rate"]:
                # Virtual Index aligned on 100% scale: +10 bps -> +1.0% virtual index step
                if not started:
                    running = 100.0
                    started = True
                    idx_list.append(round(running, 4))
                else:
                    step_bps = chg if chg is not None else 0.0
                    running = running * math.exp(step_bps / 1000.0)
                    idx_list.append(round(running, 4))
            else:
                if lvl is not None and lvl > 0:
                    idx_list.append(round(lvl, 4))
                elif chg is not None:
                    if not started:
                        running = 100.0
                        started = True
                    else:
                        running = running * (1.0 + chg / 100.0)
                    idx_list.append(round(running, 4))
                else:
                    idx_list.append(None)

        factor_series_map[fc] = RaceFactorSeries(
            factor_code=fc,
            name_zh=f_meta["name_zh"],
            unit=f_meta["unit"],
            is_rate=f_meta["is_rate"],
            index_values=idx_list,
            raw_changes=chg_list,
            raw_levels=lvl_list,
        )

    sector_timelines: dict[str, SectorWeightTimeline] = {}
    for res_sec in sector_results:
        sc = res_sec.target_sector
        w_arr: list[float] = []
        adw_arr: list[Optional[float]] = []
        rdw_arr: list[Optional[float]] = []
        for i, m in enumerate(asset_months):
            if sc == "NON_CORE":
                info = non_core_by_month[m]
                w_arr.append(round(float(info["w"] or 0.0), 2))
                adw_arr.append(round(float(info["delta_w"]), 2) if info["delta_w"] is not None else None)
                rdw_arr.append(round(float(info["raw_delta_w"]), 2) if info["raw_delta_w"] is not None else None)
            else:
                item = sw_lookup.get((sc, m))
                w_arr.append(round(item.total_weight, 2) if item else 0.0)
                adw_arr.append(round(item.delta_w, 2) if (item and item.delta_w is not None) else (0.0 if i > 0 else None))
                rdw_arr.append(round(item.raw_delta_w, 2) if (item and item.raw_delta_w is not None) else (0.0 if i > 0 else None))
        sector_timelines[sc] = SectorWeightTimeline(
            sector_code=sc,
            sector_name_zh=res_sec.target_sector_name_zh,
            weights_pct=w_arr,
            active_delta_w=adw_arr,
            raw_delta_w=rdw_arr,
        )

    race_payload = RaceChartPayload(
        months=asset_months,
        asset_id=asset.asset_id,
        asset_name_zh=asset.name_zh,
        asset_index_values=asset_index_vals,
        asset_monthly_returns=asset_rets,
        factors=factor_series_map,
        sector_timelines=sector_timelines,
    )

    return RegressionRunResponse(
        asset_id=asset.asset_id,
        asset_name_zh=asset.name_zh,
        asset_type=asset.asset_type,
        sector_results=sector_results,
        race_chart=race_payload,
    )
