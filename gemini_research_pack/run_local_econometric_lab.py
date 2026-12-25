"""
本地端／Gemini Web 統計方法研發實驗腳本（不需 Colab、不扣 AI 額度）
本機直接執行方式（於專案根目錄）：
    .\backend\.venv\Scripts\python.exe gemini_research_pack\run_local_econometric_lab.py
"""
from pathlib import Path
import warnings

import pandas as pd
import statsmodels.api as sm
from statsmodels.stats.diagnostic import acorr_ljungbox
from statsmodels.stats.stattools import durbin_watson
from statsmodels.tsa.stattools import adfuller

warnings.filterwarnings("ignore")
pd.set_option("display.max_columns", 30)
pd.set_option("display.width", 160)

HERE = Path(__file__).resolve().parent
CSV_PATH = HERE / "sample_accy14_panel_62m.csv"


def main() -> None:
    df = pd.read_csv(CSV_PATH)
    df["dW_REST_NON_TOP10_CASH_pp"] = df["rest_non_top10_and_cash_pct"].diff()
    print(f"=== 已載入 ACCY14 國泰小龍抽樣面板：{len(df)} 個月 ({df['month'].min()} ~ {df['month'].max()}) ===\n")

    # 1. X 與 Y 的定態 (ADF) 與自相關 (Ljung-Box) 體檢
    print("【檢定一】解釋變數 X 與應變數 Y 之定態 (ADF) 與序列自相關 (Ljung-Box) 體檢：")
    check_vars = {
        "X: 10Y公債殖利率月差(bps)": "tw10y_bps",
        "X: 10Y公債殖利率水準(%,對照)": "tw10y_yield",
        "X: 台股加權月報酬(%)": "taiex_ret",
        "X: 費半月報酬(%)": "sox_ret",
        "X: 美元兌台幣月變動(%)": "usd_twd_ret",
        "X: 半導體類股月報酬(%)": "SEC_SEMI_ret",
        "X: 航運類股月報酬(%)": "SEC_SHIPPING_ret",
        "Y: 半導體主動加減碼(pp)": "active_dW_SEMI_pp",
        "Y: 電子零組件主動加減碼(pp)": "active_dW_ELEC_PARTS_pp",
        "Y: 非前十大+現金月變化(pp)": "dW_REST_NON_TOP10_CASH_pp",
    }
    diag_rows = []
    for label, col in check_vars.items():
        s = df[col].dropna().astype(float)
        _, adf_p, _, _, _, _ = adfuller(s, autolag="AIC")
        lb = acorr_ljungbox(s, lags=[1, 3], return_df=True)
        p1, p3 = float(lb["lb_pvalue"].iloc[0]), float(lb["lb_pvalue"].iloc[1])
        diag_rows.append({
            "變數": label,
            "N": len(s),
            "ADF_p": round(adf_p, 4),
            "定態": "是" if adf_p < 0.05 else "否(單根!)",
            "LB(1)_p": round(p1, 4),
            "LB(3)_p": round(p3, 4),
            "i.i.d.診斷": "具序列相關(非i.i.d.)" if min(p1, p3) < 0.05 else "無明顯線性自相關",
        })
    print(pd.DataFrame(diag_rows).to_string(index=False))
    print()

    # 2. 落後期數比較 (Lag-1 vs Lag-2 vs Lag 1+2 vs 兩期均值)
    print("【檢定二】嚴格前期 X 預測後期 Y（以 active_dW_SEMI_pp 半導體加減碼為例）落後期數 PK：")
    target_y = "active_dW_SEMI_pp"
    base_x = ["tw10y_bps", "sox_ret", "usd_twd_ret", "dxy_ret", "SEC_SEMI_ret"]
    work = df[["month", target_y] + base_x].copy()
    for c in base_x:
        work[f"{c}_L1"] = work[c].shift(1)
        work[f"{c}_L2"] = work[c].shift(2)
        work[f"{c}_MA2"] = 0.5 * (work[c].shift(1) + work[c].shift(2))
    aligned = work.dropna().reset_index(drop=True)

    specs = {
        "A. Lag-1 (X_{t-1})": [f"{c}_L1" for c in base_x],
        "B. Lag-2 (X_{t-2})": [f"{c}_L2" for c in base_x],
        "C. Lag 1+2 並存": [f"{c}_L1" for c in base_x] + [f"{c}_L2" for c in base_x],
        "D. 前兩期均值動能": [f"{c}_MA2" for c in base_x],
    }
    comp_rows = []
    for name, cols in specs.items():
        res = sm.OLS(aligned[target_y].astype(float), sm.add_constant(aligned[cols].astype(float))).fit(
            cov_type="HAC", cov_kwds={"maxlags": 3}
        )
        sigs = [k for k, p in res.pvalues.items() if k != "const" and p < 0.05]
        comp_rows.append({
            "規格": name,
            "N": int(res.nobs),
            "K": len(cols),
            "R2(%)": round(res.rsquared * 100, 2),
            "Adj_R2(%)": round(res.rsquared_adj * 100, 2),
            "AIC": round(res.aic, 2),
            "BIC": round(res.bic, 2),
            "DW": round(float(durbin_watson(res.resid)), 3),
            "顯著因子(p<0.05)": ",".join(sigs) if sigs else "-",
        })
    print(pd.DataFrame(comp_rows).to_string(index=False))
    print()

    # 3. 多商業類別 Y1..Y9 全景輪動矩陣
    print("【檢定三】多商業類別 Y1~Y9（含非前十大+現金部位）全景輪動矩陣：")
    y_targets = {
        "Y1_半導體": "active_dW_SEMI_pp",
        "Y2_電子零組件": "active_dW_ELEC_PARTS_pp",
        "Y3_電腦週邊": "active_dW_COMP_PERIPH_pp",
        "Y4_其他電子": "active_dW_OTHER_ELEC_pp",
        "Y5_通信網路": "active_dW_COMM_NET_pp",
        "Y6_光電業": "active_dW_OPTO_pp",
        "Y7_航運業": "active_dW_SHIPPING_pp",
        "Y8_化學工業": "active_dW_CHEMICAL_pp",
        "Y9_非前十大+現金": "dW_REST_NON_TOP10_CASH_pp",
    }
    common_x = ["tw10y_bps", "sox_ret", "taiex_ret", "usd_twd_ret", "SEC_SHIPPING_ret"]
    panel = df[["month"] + list(y_targets.values()) + common_x].copy()
    lag_cols = [f"{c}_L1" for c in common_x]
    for c in common_x:
        panel[f"{c}_L1"] = panel[c].shift(1)
    reg_p = panel.dropna(subset=lag_cols + list(y_targets.values())).reset_index(drop=True)

    scenario = {
        "tw10y_bps_L1": 15.0,
        "sox_ret_L1": -6.0,
        "taiex_ret_L1": -3.5,
        "usd_twd_ret_L1": 1.2,
        "SEC_SHIPPING_ret_L1": 4.0,
    }
    mat = []
    for yl, yc in y_targets.items():
        res = sm.OLS(reg_p[yc].astype(float), sm.add_constant(reg_p[lag_cols].astype(float))).fit(
            cov_type="HAC", cov_kwds={"maxlags": 3}
        )
        pred = float(res.params["const"]) + sum(float(res.params[k]) * v for k, v in scenario.items())
        act = f"加碼({pred:+.2f}pp)" if pred > 0.25 else (f"減碼({pred:+.2f}pp)" if pred < -0.25 else f"持平({pred:+.2f}pp)")
        r_info = {"類別(Y)": yl, "Adj_R2(%)": round(res.rsquared_adj * 100, 2), "情境預測": act}
        for lc in lag_cols:
            b, p = float(res.params[lc]), float(res.pvalues[lc])
            star = "**" if p < 0.01 else ("*" if p < 0.05 else "")
            r_info[lc] = f"{b:+.3f}{star}"
        mat.append(r_info)
    print(pd.DataFrame(mat).to_string(index=False))


if __name__ == "__main__":
    main()
