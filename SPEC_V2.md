# Project SPEC: 台股基金／ETF 歷史板塊歸因與動態賽跑分析網頁 (V2 完整定案版)

## 0. 基礎建設前置檢查與資安紅線（Phase 0 — 最高優先級）

**致 AI Coding Agent (Antigravity)：在開始建置任何雲端部署或連線程式碼前，必須嚴格遵守以下規範：**

1. **先驗收基礎建設，未就緒前維持純本地開發**：
   - 確認 **GitHub、Vercel、Supabase、Render/Railway** 帳號與專案狀態；若未就緒，先以「本地可運行（Localhost）」完成驗證，並在需要雲端帳號時主動暫停提示。
   - 切勿硬編碼假的雲端 URL 或金鑰。
2. **機密金鑰零暴露原則（Zero-Exposure Policy）**：
   - **嚴禁寫死（Hardcode）**：所有資料庫密碼、`DATABASE_URL`、`SUPABASE_SERVICE_ROLE_KEY`、第三方 API Key 一律透過環境變數注入。
   - **前後端隔離**：前端（Vercel / React）僅允許放入公開設定（如 `VITE_API_BASE_URL`），**絕對禁止**放入 `SERVICE_ROLE_KEY` 或資料庫密碼。
   - **Git 防護**：專案根目錄必備 `.gitignore`（排除 `.env`、`.env.local`、`*.db`、`__pycache__/`），僅提供 `.env.example` 範本。

---

## 1. 專案目標與置頂免責警語
- **研究命題**：回頭檢視單一基金／ETF（預設 Benchmark：`國泰小龍基金 / ACCY14`）的歷史操作受哪些因子影響——以 `1M` 與 `趨勢差 (3M累積 - 1M)` 的 X 因子變化，預測本期基金對各核心類股的加減碼，並同時檢視「**a. 真實持股數變動（主動意圖）**」與「**b. 金額／權重比率變動（風控曝險結果）**」。
- **置頂免責警語（必須醒目顯示於頁首或步驟二上方）**：
  > 「本網頁之分析結果，係建立在一個極端且必然失真的假設之上：『假設基金經理人對未來市場完全沒有任何預設性判斷，單純只依據最新與歷史的價格波動來機械式調整持股。』現實中主動式經理人的操盤高度依賴基本面研究與未來預期，因此本模型結果必然與實務不符，內容僅供量化統計探討與茶餘飯後趣談，不構成任何投資建議或參考價值。」

---

## 2. 技術棧與部署拓撲（Monorepo 結構）
- **Repo 結構**：單一 GitHub Repo，內分 `/frontend` 與 `/backend`。
- **前端 (`/frontend`)**：React + Vite + Tailwind CSS + ECharts。
  - 部署平台：**Vercel**（直連，不需前置 Cloudflare）。
- **後端 (`/backend`)**：Python + FastAPI + Pandas + statsmodels + scikit-learn。
  - 部署平台：**Vercel Python Functions（東京 `hnd1`，現行已串通線上運行）**，並同步保留 **Render（新加坡節點）／Railway** 純 CPU 標準部署相容性（不呼叫 Colab/GPU）。
- **資料庫**：**Supabase (PostgreSQL)**（運算與儲存分離；使用 Pooler 連線字串，東京 `ap-northeast-1`）。

---

## 3. 核心計量模型規格（定案：1B + 2B + 3A）

### 3.1 應變數 $Y$：6 維閉環板塊系統（支援 1B / 1A / 1C 切換）
- 依單一基金歷史平均權重，固定收斂為 **Top 4 核心板塊 ＋ `NON_CORE`（其他曾進榜）＋ `REST`（第 11 名以後＋現金）**，構成加總恆等於 `100%` 的 6 維閉環系統。
- **離線批次預計算（Pre-aggregation）以下三軌欄位，確保前端切換零延遲**：
  1. **1B 主口徑（真實股數回推版）**：
     - 單股估算股數：$\text{Shares}_{i,t} = \frac{\text{AUM}_t \times (\text{weight\_pct}_{i,t} / 100)}{P_{i,t}}$
     - 板塊股數變動率 / 流量（`shares_delta_pct`）：反映排除漲跌後經理人的**真實買賣意圖**。
  2. **1A 備選口徑（漂移扣除近似版）**：
     - $\Delta W^{\text{active}}_{s,t} = W_{s,t} - W_{s,t-1} \cdot \frac{1 + R_{s,t}}{1 + R_{f,t}}$（欄位 `delta_w`）
  3. **b. 金額／權重比率口徑（對照組）**：
     - 未扣漂移之原始權重差 $\Delta W^{\text{raw}}_{s,t} = W_{s,t} - W_{s,t-1}$（欄位 `raw_delta_w`）。
  4. **1C 預留**：保留 PCA 主成分降維目標軸（`PC1`, `PC2`）計算函式介面。
- **背離標記邏輯（四象限）**：前端並列顯示 `a. 股數變動` 與 `b. 金額比率變動`，自動標記：**價量齊增（追價） / 被動減碼（股數↓比重↑） / 逢低承接（股數↑比重↓） / 雙降（退場）**。

### 3.2 自變數 $X$：2B（1M + 動能差）
- 每個勾選的基礎因子 $f$，於後端自動展開為兩個變數：
  1. **`f_1M`**：前 1 個月（$t-1$）報酬率（`%`）或利差變動（`bps`）。
  2. **`f_DIFF`（趨勢動能差）**：`(前 3 個月累積報酬 t-3~t-1) - (前 1 個月報酬 t-1)`，捕捉中線趨勢與短線急拉／急殺的差異。
- **自由度防呆限制**：因 `2B` 會使自變數數量翻倍，在 $N \approx 58$ 的小樣本限制下，前端限制基礎因子勾選上限為 **5～6 個**（展開後為 10～12 個變數）。

### 3.3 估計器：3A（OLS + HAC 與 RidgeCV 雙軌並陳）
- **OLS + HAC (`statsmodels`)**：`cov_type='HAC'`, `maxlags=3`；負責輸出 $\beta$、$t$ 值、$p$-value、顯著性標記（$p < 0.05$）與含截距項之中心化 **VIF**（`VIF > 5.0` 亮黃燈警告）。
- **RidgeCV (`scikit-learn`)**：先以 `StandardScaler` 標準化 $X$，執行 L2 正則化交叉驗證；負責輸出**抗過擬合係數（`ridge_beta`）**、最佳懲罰強度 `alpha` 與滾動擴張視窗之 **樣本外預測誤差（`oos_rmse`）**。
- **跨板塊替代矩陣**：同步計算並回傳 6 維板塊應變數之間的 **6×6 相關矩陣**。

---

## 4. Supabase (PostgreSQL) 資料表擴充 Schema
沿用既有 7 張表結構，針對 `1B` 新增與擴充以下項目（預估總增量約 15～25 MB，總容量遠低於免費層 500 MB 上限）：
1. **新增 `stock_prices_monthly`（全市場共用個股月收盤表）**：
   - `stock_id` (PK, Text), `month` (PK, Text), `close_price` (Float)
2. **擴充 `asset_performance_monthly` 表**：
   - 新增欄位：`aum_twd` (Float，月底基金總規模，單位：元)
3. **擴充 `holdings_raw` 表**：
   - 新增欄位：`est_shares` (Float，離線預計算之估算股數)
4. **擴充 `sector_weights_monthly` 表**：
   - 保留 `raw_delta_w`、`delta_w`（1A），新增 `shares_delta_pct`（1B，真實股數變動）

---

## 5. 後端 API 規格 (FastAPI)
1. `GET /api/assets/catalog`（新增：供步驟一彈出式分類瀏覽視窗使用）
   - 一次回傳資料庫全部已建檔基金／ETF 清單（232 檔），包含：`asset_id`、`name_zh`、`short_name_zh`、`asset_type`（`FUND` 主動基金 / `ETF` 原型 ETF）、`company_name`（投信／基金公司名稱，ETL 須 100% 補齊不留空值）、`dividend_type`（配息／配股類型標籤：如 `高股息/配息型` vs. `累積/成長型`）、`total_months`、`effective_regression_months`。
2. `GET /api/assets/search?q={query}`
   - 支援名稱模糊搜尋或代碼精準比對（如 `國泰小龍基金` / `ACCY14`）；查無回傳 HTTP `404`。
   - 命中後檢查快取與新鮮度，回傳標的資訊、實際月數與預設核心因子（5 項）。
3. `POST /api/regression/run`
   - Request Body：
     ```json
     {
       "asset_id": "ACCY14",
       "y_mode": "1B_SHARES" | "1A_DRIFT" | "RAW_WEIGHT",
       "lag_mode": "2B_1M_DIFF",
       "factors": ["TW10Y_BPS", "TAIEX_RET", "SOX_RET", "USD_TWD_RET", "SEC_SEMI"]
     }
     ```
   - 驗證：`factors` 數量上限 6 個（展開 2B 後上限 12 個）。
   - Response Body：
     - `sector_results`：6 個籃子各自的 OLS 摘要（`adj_r2`、`f_pvalue`）、`RidgeCV` 摘要（`alpha`、`oos_rmse`）、以及各因子的 `beta`, `std_beta`, `ridge_beta`, `p_value`, `vif`, `vif_warning` 與四象限背離標記摘要。
     - `correlation_matrix_6x6`：6 維板塊加減碼相關矩陣（供前端繪製熱力圖）。
     - `race_chart`：主檔基金與前五大因子之完整月頻原始序列。

---

## 6. 前端 UI 與互動規格 (React + ECharts)
0. **步驟一上方：5 組全站網頁主題配色切換器（Theme Switcher）**
   - 於步驟一上方醒目排列 **5 組主題配色按鈕**，讓使用者自由切換喜好的視覺風格（選擇結果寫入 `localStorage` 跨次記憶，且 **全站面板與 ECharts 折線圖／熱力圖座標文字與背景同步連動**）：
     1. **`[資工黑]`**（深邃終端暗黑風，Slate / Indigo 高對比夜視配色）
     2. **`[專業銀]`**（投信機構白銀灰商務亮色風，白底銀灰邊框適合簡報截圖）
     3. **`[輕鬆藍]`**（柔和北歐霧藍護眼風格，清爽藍白調）
     4. **`[金融金]`**（彭博／私人銀行曜石黑金風格，黑底暖金強調色）
     5. **`[森林綠]`**（量化研究靜謐鼠尾草／墨綠護眼風格）
1. **步驟一：彈出式分類瀏覽選擇器（Modal Picker）＋ 快速檢索**
   - 免背基金代號！將原本單純文字搜尋升級為**「開啟基金／ETF 分類總覽彈出視窗（Modal）」**為主（保留彈窗內即時關鍵字過濾）：
     - 支援勾選／切換依 **「基金／投信公司」**（如國泰投信、元大投信、富邦投信、群益投信、復華投信、安聯投信等）或 **「標的與配股／配息類型」**（境內主動型股票基金 vs. 台股原型 ETF；配息／高股息型 vs. 累積／不配息成長型）進行交叉篩選與分組瀏覽。
     - 清楚列出資料庫內所有可選基金名稱、代碼與歷史月數，**點選任一列即自動關閉彈窗並直接帶入載入分析**。
2. **步驟二：口徑與因子面板**
   - **目標口徑切換**：`[ 1B 真實股數變動 (主動意圖) | 1A 近似扣漂移 | b. 金額/權重比率 ]`。
   - **因子勾選**：預設勾選核心 5 項（因 2B 雙變數展開，上限鎖定 6 個）。
   - 按下 `Submit` 執行運算。
3. **步驟三：雙軌迴歸結果與 6×6 輪動矩陣**
   - 頁籤呈現 6 維閉環各籃子之 `OLS (beta, p-value, VIF)` 與 `RidgeCV (ridge_beta, OOS RMSE)` 對照表，以及 `a. 股數變動` vs `b. 金額比率變動` 四象限背離標記。
   - **6×6 輪動熱力圖**：以 ECharts Heatmap 視覺化色塊呈現跨板塊加減碼替代／互補相關係數。
4. **步驟四：動態逐月賽跑折線圖（ECharts）**
   - 同圖展示主檔基金與影響力前五大因子、支援指定起始月與觀察長度、播放／暫停與拖曳拉桿、`[ 對齊起點 (左側=100%) | 對齊終點 (右側=100%) ]` 切換。
5. **每一步驟（步驟一 ～ 步驟四）尾端：預設收合之「金融／統計科普與數學公式說明」手風琴區塊（Collapsible Educational Note）**
   - 每個步驟卡片最下方皆設置一個**預設收合**的說明列（例如 `💡 點此展開本步驟之金融／統計設定說明與計算公式`），點選展開後顯示白話科普與精確數學公式（支援 KaTeX 渲染）：
     - **步驟一科普**：說明資料來源庫（SITCA 公會前十大持股 `IN2629`、規模淨值 `IN2201`、證交所／櫃買收盤價）、滾動最多 60～61 個月資料區間，以及核心板塊摘要（如 `半導體業 均 25.0% (最新 7.8%)`）中「歷史平均權重 $\bar{W}_s = \frac{1}{T}\sum_{t=1}^{T} W_{s,t}$」與「最新一期月底前十大持股該產業權重加總 $W_{s,T}$」的計算定義與 `1C` 主成分分析（PCA）降維概念。
     - **步驟二科普**：說明三種 $Y$ 口徑公式（`1B` 真實股數回推 $\text{Shares}_{i,t} = \frac{\text{AUM}_t \cdot (w_{i,t}/100)}{P_{i,t}}$、`1A` 價格漂移扣除 $\Delta W^{\text{active}}_{s,t}$、`b.` 原始權重差 $\Delta W^{\text{raw}}_{s,t}$），以及 `2B` 雙變數展開（短期 `1M` $X_{t-1}$ 與中期趨勢動能差 `3M-1M`）與 $N \approx 58$ 小樣本自由度上限（為何限制最多勾選 6 個基礎因子）。
     - **步驟三科普**：說明 6 維閉環系統（$\sum_{m=1}^{6} W_{m,t} = 100\%$）、Newey-West HAC 穩健標準誤、中心化 VIF 共線性門檻（$>5$）、`RidgeCV` L2 正則化收縮與滾動擴張視窗樣本外誤差 `OOS RMSE`、四象限價量背離定義，以及 6×6 跨板塊替代相關係數矩陣之判讀方式。
     - **步驟四科普**：說明動態賽跑圖「對齊起點（$I_t / I_{t_{\text{start}}} \times 100\%$）」與「對齊終點（$I_t / I_{t_{\text{end}}} \times 100\%$）」的歸一化數學公式，以及利率類 `bps` 因子轉換為同軸虛擬指數（$I_t = I_{t-1} \cdot \exp(\Delta\text{bps}_t / 1000)$，即 $+10\text{ bps} \approx +1\%$）的對照原理。
