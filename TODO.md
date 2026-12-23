# 後續待辦與統計模型檢討紀錄（Roadmap & Econometric Review）

> 紀錄日期：2026-12-23

## 1. 產出完整資訊流程架構圖（System & Data Flow Architecture）
- 繪製從外部公開資料源（SITCA 前十大持股、TPEx 10 年期公債殖利率、TWSE/TPEx 類股指數、Yahoo/CBC 總經指標）→ 本地／雲端資料庫表結構 → 價格自然漂移扣除（$\Delta W^{\text{active}}_{s,t}$）→ 計量迴歸引擎 → 前端四步驟互動視覺化的端到端資訊流與時間戳對齊架構圖。

## 2. 統計模型設定與應變數 $Y$ 結構深度檢討
- **嚴格檢核「前期 $X$ → 後期 $Y$」時間因果對齊（杜絕同期與前視偏誤 Look-ahead Bias）**：
  - 逐行審查 `backend/app/regression.py` 與 ETL 月份對齊邏輯，確保應變數 $Y_t$ 僅使用 $t-k$（$k \ge 1$）已實現之歷史資訊，絕不混入同期（$t$）或未來（$t+1$）的 $X$。
  - 同步檢視前端賽跑圖與說明文字的時間軸呈現，區分「歷史指數累積走勢對照」與「前期因子對次期加減碼之預測關係」，避免視覺上造成同期混淆。
- **多類別應變數 $Y_1, Y_2, Y_3, \dots$ 全景拆解（跨板塊加減碼輪動視角）**：
  - 將目標基金拆解後之各商業類別部位（$Y_1, Y_2, Y_3, \dots$）以及**未進前十大／現金與其他部位殘差（$100\% - \sum W_{\text{top10}, t}$ 或 SITCA 基金資產配置現金比例）**納入完整體系各跑一遍（或評估 Seemingly Unrelated Regressions, SUR / 跨板塊聯立視角）。
  - 在介面與報表上支援**跨類別橫向總覽**，直觀回答諸如：「在特定前期總經／市場情境下，國泰小龍傾向**當期加碼航運 ＆ 減碼電子 ＆ 持平現金**」的板塊輪動結論。

## 3. 解釋變數 $X$ 之落後期數（Lag Structure）與非 i.i.d. 時間序列檢定
- **檢驗 $X$ 與殘差之非 i.i.d. 特性（Stationarity & Autocorrelation Diagnostics）**：
  - 金融與總經月資料 $X_t$ 未必符合 i.i.d. 假設（可能具自我相關、波動叢聚或非定態）。
  - 規劃補入時間序列前處理與診斷檢定：
    - **定態檢定**：ADF（Augmented Dickey-Fuller）單根檢定，確認水準值／差分值／報酬率序列定態。
    - **序列相關檢定**：對各 $X_t$（ACF / Ljung-Box Q 檢定）與迴歸殘差 $\hat{\varepsilon}_t$（Breusch-Godfrey LM / Durbin-Watson 檢定）進行檢驗，確認目前 Newey-West HAC (`maxlags=3`) 是否足夠或需調整結構。
- **探索最佳落後期數規格（Lag Selection：$t-1$ vs. $t-2$ vs. $t-1, t-2$ 並存 vs. 兩期累積 $t-2 \to t-1$）**：
  - 基金經理人決策至月底前十大持股反映，可能橫跨 1 個月（$t-1$）、2 個月（$t-2$），或受連續兩期趨勢（$1+2$ 期累積／Distributed Lag 模型）驅動。
  - 設計 Lag 規格切換與模型比較機制（以 Adjusted $R^2$、AIC / BIC 資訊準則及樣本數 $N=60$ 下之自由度懲罰綜合評估，避免自變數翻倍造成過擬合）。
