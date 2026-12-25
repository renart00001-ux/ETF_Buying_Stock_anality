# V2 延伸變動任務總表（依 `SPEC_V2.md` 重新編列・原子化分階段路線圖）

> **對應規格文件**：`SPEC_V2.md`（核心模型定案：**`1B + 2B + 3A`**）
> **防斷線執行原則**：以下每個子任務（`V2-1.1` ～ `V2-6.2`）皆設計為**「完成後專案可獨立編譯與測試通過」**之原子化單元，施工時配合 `quota-safe-guard` 自動維護進度點。

---

## 現況盤點（V1 已完成項目 vs. V2 待升級差異）

- **已就緒基礎建設（Phase 0 已達標）**：
  - GitHub 單一 Monorepo（`/frontend` + `/backend`，`.gitignore` 零金鑰暴露已驗證）。
  - Supabase PostgreSQL（東京 `ap-northeast-1`，`tw-fund-sector-ra`，現有 7 張表 + RLS + 唯讀帳號已上線）。
  - Vercel 線上環境（`https://etf-buying-stock-anality.vercel.app`，前端與東京 `hnd1` FastAPI 已串通；後續亦相容獨立部署至 Render 新加坡節點／Railway）。
  - 置頂免責警語、步驟一模糊搜尋、步驟四動態賽跑折線圖（起終點 100% 對齊／區間裁切／時間軸播放）皆已到位。
- **盤點發現的現成資料紅利**：
  - 現有 `backend/.etl_cache/in2201_*.json` **其實已抓妥 62 個月全市場基金月底總規模 `aum`（元）**，無須重爬 SITCA `IN2201` 即可直接回填 `aum_twd`！
  - 全市場 232 檔基金／ETF 近 61 個月前十大持股合計僅涉及 **622 檔不重複上市櫃個股／ETF**，只需補抓 TWSE / TPEx 月底收盤行情即可 100% 覆蓋 `stock_prices_monthly`。

---

## Phase V2-1：資料庫 Schema 擴充與個股月收盤價／真實股數 ETL（本地先行驗證）

- [ ] **V2-1.1 擴充 SQLAlchemy ORM 模型與本地 SQLite Schema 遷移腳本**
  - 修改 `backend/app/models.py`：
    1. 新增 `StockPricesMonthly`（`stock_prices_monthly`：複合主鍵 `stock_id, month`, `close_price`）。
    2. `AssetMaster` 擴充／補齊 `company_name`（投信公司標準名稱，100% 無空值）與 `dividend_type`（配股／配息分類標籤，如 `配息/高股息型` vs `累積/成長型`，供步驟一分類彈窗篩選）。
    3. `AssetPerformanceMonthly` 新增 `aum_twd: Mapped[Optional[float]]`（月底基金總規模，元）。
    4. `HoldingsRaw` 新增 `est_shares: Mapped[Optional[float]]`（估算持股數）。
    5. `SectorWeightsMonthly` 新增 `shares_delta_pct: Mapped[Optional[float]]`（`1B` 板塊真實股數變動流量／比率），並確認 6 維閉環籃子（Top 4 核心板塊 + `NON_CORE` + `REST`）儲存規範。
  - 撰寫無損欄位升級輔助腳本（`ALTER TABLE ... ADD COLUMN IF NOT EXISTS`），確保不破壞既有本地測試。

- [ ] **V2-1.2 擷取 TWSE（上市）＋ TPEx（上櫃）62 個月月底個股收盤價並寫入 `stock_prices_monthly`**
  - 新增 `backend/app/etl/fetch_stock_prices.py`（含本地 `.etl_cache/stock_prices/` 快取）：
    - 以每月月底交易日批次擷取證交所 `MI_INDEX` 與櫃買中心每日收盤行情（62 個月 × 2 市場 ≈ 124 次請求即可一次取得全市場數千檔收盤價，涵蓋全部 622 檔持股標的）。
    - **防分割／面額變更失真處理**：偵測單月價格劇烈斷層（如 ETF／個股 1 拆 4 分割），於計算跨月股數變動時做分割因子校正或穩健Winsorize防呆，避免假性股數暴增 300%。

- [ ] **V2-1.3 回填 `aum_twd`、離線預計算 `est_shares`、`1B (shares_delta_pct)` 與 6 維閉環籃子（`NON_CORE` + `REST`）**
  - 由既有 `in2201` 快取回填 `asset_performance_monthly.aum_twd`。
  - 預計算每筆前十大持股 $\text{Shares}_{i,t} = \frac{\text{AUM}_t \times (\text{weight\_pct}_{i,t}/100)}{P_{i,t}}$ 寫入 `holdings_raw.est_shares`。
  - 針對每檔基金建立 **6 維閉環板塊序列（Top 4 核心板塊 + `NON_CORE` 其他進榜類股 + `REST` 第 11 名以後與現金 $100\% - \sum W_{\text{top10},t}$）**：
    - 預計算並落庫三軌應變數：`shares_delta_pct`（`1B` 主口徑：固定前期價格計價之主動股數流量占規模比 / 板塊股數變動率）、`delta_w`（`1A` 扣漂移近似口徑）、`raw_delta_w`（`b.` 原始金額權重差口徑）。

---

## Phase V2-2：核心計量引擎 V2 升級（`1B/1A/1C` × `2B` × `3A`）

- [ ] **V2-2.1 安裝 `scikit-learn` 並實作 `2B`（`1M` + `3M-1M` 趨勢動能差）特徵展開器**
  - 於 `backend/requirements.txt` 加入 `scikit-learn`（驗證 Python 3.12 相容與套件體積）。
  - 於 `backend/app/regression.py` 實作嚴格無前視偏誤之 `2B` 特徵展開：
    - 對每個基礎因子 $f$（上限 6 個）：
      - `f_1M`：$X_{f, t-1}$（前 1 月報酬 `%` 或利差 `bps`）。
      - `f_DIFF`：$X_{f, t-3 \to t-1} - X_{f, t-1}$（利率 `bps` 採前 3 月累積變動減前 1 月變動 $= \Delta_{t-3} + \Delta_{t-2}$；指數報酬 `%` 採前 3 月複利累積報酬減前 1 月報酬），有效對齊樣本 $N \approx 58$（`2022-02` ～ `2026-11`）。

- [ ] **V2-2.2 實作 `3A` 雙軌估計器（`OLS + HAC` 並列 `StandardScaler + RidgeCV` + 滾動擴張視窗 `OOS RMSE`）**
  - 對 6 維閉環籃子（Top 4 + `NON_CORE` + `REST`）同步執行：
    1. **OLS + HAC (`maxlags=3`)**：計算 $\beta$、`std_beta`、$t$ 值、$p$-value、顯著標記（$p<0.05$）與含常數項之中心化 **VIF**（`VIF > 5.0` 警告）。
    2. **RidgeCV (`scikit-learn`)**：`StandardScaler` 標準化展開後之 $X$，以 `RidgeCV(alphas=np.logspace(-2, 3, 50))` 選出最佳 `alpha`、輸出標準化抗過擬合係數 `ridge_beta`，並以擴張視窗（Expanding Window，例如自第 30 期起逐月滾動預測下一期）計算真實樣本外預測誤差 **`oos_rmse`**（與 Naive 零預測基準 RMSE 對照）。

- [ ] **V2-2.3 實作 6×6 跨板塊替代相關矩陣、四象限背離標記與 `1C` PCA 預留介面**
  - 計算該標的 6 維籃子應變數序列之間的 **6×6 Pearson 相關係數矩陣**（`correlation_matrix_6x6`）。
  - 實作每期／最新期與因子方向之 **`a. 股數變動 (1B)` vs `b. 金額權重變動 (RAW)` 四象限背離標記**：
    1. **價量齊增（追價）**：股數↑ ＆ 比重↑
    2. **被動減碼（逢高調節）**：股數↓ ＆ 比重↑
    3. **逢低承接（左側佈局）**：股數↑ ＆ 比重↓
    4. **雙降（退場）**：股數↓ ＆ 比重↓
  - 預留 `compute_pca_targets(Y_6d_matrix, n_components=2)`（`1C` `PC1`, `PC2` 主成分降維函式介面與單元測試）。

---

## Phase V2-3：FastAPI 介面與自動化測試升級

- [ ] **V2-3.1 更新 Pydantic Schemas 與 API 端點規格（`/api/assets/catalog`、`/api/assets/search` & `/api/regression/run`）**
  - 更新 `backend/app/schemas.py` 與 `backend/app/main.py`：
    - 新增 `GET /api/assets/catalog`：回傳全部 232 檔標的完整分類目錄（含 `company_name` 投信公司、`asset_type` 基金/ETF、`dividend_type` 配股/配息類型、有效歷史月數），供步驟一彈出視窗零延遲分類篩選。
    - `/api/assets/search`：預設推薦核心因子調整為 **5 項**（配合 `2B` 上限 6 項）。
    - `POST /api/regression/run`：支援 `y_mode` (`"1B_SHARES" | "1A_DRIFT" | "RAW_WEIGHT"`)、`lag_mode` (`"2B_1M_DIFF"`，向下相容 `"LAG1"`)，強制驗證 `1 <= len(factors) <= 6`（超過回傳 HTTP `422`），回傳 6 維 `sector_results`（含 OLS + RidgeCV + 四象限摘要）、`correlation_matrix_6x6` 與 `race_chart`。
- [ ] **V2-3.2 擴充 `backend/tests/test_api.py` 完整自動化測試**
  - 驗證：6 維閉環結構完整性、`2B` 無前視偏誤時間對齊、因子超過 6 個之 `422` 攔截、`RidgeCV` (`alpha`, `oos_rmse`) 數值合理性、6×6 相關矩陣對稱性與對角線為 `1.0`、`1C` PCA 預留函式可正常呼叫。

---

## Phase V2-4：前端 React + ECharts V2 互動介面、主題配色與科普區塊升級

- [ ] **V2-4.0 新增全站 5 組網頁主題配色切換器（Theme Switcher，置於步驟一上方）**
  - 建立 CSS 主題變數系統與 React `ThemeContext`（持久化儲存於 `localStorage`），於步驟一上方提供 5 組一鍵切換按鈕，並同步連動 ECharts 折線圖與熱力圖之明暗座標／底色配置：
    1. **`[資工黑]`**（預設深邃暗黑終端風）
    2. **`[專業銀]`**（投信白銀灰商務簡報亮色風）
    3. **`[輕鬆藍]`**（柔和北歐霧藍護眼風）
    4. **`[金融金]`**（彭博／私銀曜石黑金風）
    5. **`[森林綠]`**（量化研究靜謐墨綠／鼠尾草護眼風）

- [ ] **V2-4.1A 升級步驟一：彈出式基金／ETF 分類瀏覽選擇視窗（Modal Picker — 免背代號）**
  - 新增 `AssetPickerModal.tsx` 並整合至 `Step1AssetSearch.tsx`：
    - 點擊「瀏覽／篩選全部基金與 ETF」開啟彈出視窗，可勾選依 **「基金公司（投信別）」** 或 **「配股／標的類型（主動股票基金 / 原型 ETF / 配息高股息型 / 累積成長型）」** 篩選與分組檢視目前資料庫全部 232 檔標的（亦支援視窗內即時關鍵字過濾），點選任一檔即自動帶入並執行分析。

- [ ] **V2-4.1B 升級步驟二面板：新增 `Y` 目標口徑三軌切換器與基礎因子上限 6 項防呆**
  - 修改 `Step2FactorSelector.tsx`、`types.ts`、`api.ts`、`App.tsx`：
    - 新增醒目 Segmented Toggle：**`[ 1B 真實股數變動 (主動意圖) | 1A 近似扣漂移 | b. 金額/權重比率 ]`**（切換後可零延遲觸發重算或隨 Submit 送出）。
    - 將因子勾選上限由 10 項收斂為 **6 項**（預設自動勾選 5 項核心因子），並清楚標示：「*每個因子將自動展開為 `1M (短期)` 與 `3M-1M (中期趨勢差)` 雙變數（已選 $k \times 2 = 2k$ 項自變數）*」。

- [ ] **V2-4.2 升級步驟三面板：6 維閉環頁籤、OLS vs RidgeCV 雙軌並陳表、四象限背離徽章與 ECharts 6×6 輪動熱力圖**
  - 修改 `Step3RegressionPanel.tsx`（並拆分子元件保持清爽）：
    - 頁籤固定呈現 **6 維閉環籃子**（Top 4 核心板塊 + `其他曾進榜 NON_CORE` + `非前十大與現金 REST`）。
    - 頂部指標卡並排顯示 **OLS (`Adj. R²`, `F p-val`, `VIF 體檢`)** 與 **RidgeCV (`最佳懲罰 α`, `樣本外 OOS RMSE`)**，以及該板塊 **`a. 股數變動` vs `b. 比重變動` 四象限背離狀態徽章**。
    - 係數表完整呈現展開後之 `1M` 與 `趨勢差 (3M-1M)` 各項變數的 `OLS β`、`Std. β`、`Ridge β`（雙色長條對照 OLS 與 L2 收縮幅度）、`HAC p-value` 與 `VIF`。
    - 新增 **ECharts 6×6 跨板塊加減碼輪動熱力圖（Heatmap）**：藍紅發散色階直觀呈現「加碼 A 板塊 vs. 減碼 B 板塊／動用現金」的替代係數。

- [ ] **V2-4.3 新增每一步驟（步驟一 ～ 步驟四）尾端「預設收合之金融／統計科普與數學公式說明」區塊**
  - 建立共用可收合手風琴元件 `StepMethodologyNote.tsx`（引入輕量 KaTeX 數學公式渲染，預設收合不佔空間，點擊展開）：
    - **步驟一尾端**：說明公開數據來源庫、最多 60～61 個月滾動資料限制、前十大持股聚合方式、`均 X% (最新 Y%)` 各自代表的統計意義與計算式（$\bar{W}_s = \frac{1}{T}\sum_{t=1}^{T} W_{s,t}$ vs. $W_{s,T}$），以及主成分分析（PCA）萃取持股共動相關性之統計概念。
    - **步驟二尾端**：說明 `1B` 真實股數回推、`1A` 價格漂移扣除、`b.` 原始權重差三套應變數公式差異，以及 `2B`（`1M` 短期 + `3M-1M` 趨勢差）展開邏輯與小樣本自由度限制。
    - **步驟三尾端**：說明 6 維閉環系統、Newey-West HAC 穩健標準誤、VIF 共線性診斷、`RidgeCV` 正則化係數與樣本外 `OOS RMSE`、四象限背離定義及 6×6 替代矩陣判讀法。
    - **步驟四尾端**：說明賽跑圖起點／終點 100% 歸一化公式，以及利率 `bps` 轉同軸虛擬指數（$+10\text{ bps} \approx +1\%$）之數學轉換。

- [ ] **V2-4.4 本地端 Chrome DevTools MCP 實機互動與零報錯驗證**
  - 啟動本地前後端，透過 Chrome DevTools MCP 自動測試：5 組主題配色亮暗切換、步驟一彈出視窗依基金公司／配股類型點選帶入、四步驟尾端科普與公式展開渲染、`1B / 1A / RAW` 三口徑切換與 6×6 熱力圖，確認 Console 與 Network 100% `200 OK` 零錯誤。

---

## Phase V2-5：Supabase 雲端資料庫升級與部署同步

- [ ] **V2-5.1 升級 Supabase PostgreSQL Schema、設定新表 RLS 並批次同步增量資料**
  - 透過 Supabase MCP `apply_migration` 新增 `public.stock_prices_monthly`（啟用 RLS + `ra_app_reader` 唯讀授權）與擴充既有 3 張表的新欄位。
  - 更新 `backend/app/etl/migrate_sqlite_to_pg.py` 並將完整新資料高速匯入東京 Supabase，執行 `ANALYZE` 與 `get_advisors` 資安檢查確認 `0` 風險。

- [ ] **V2-5.2 部署後端與前端至雲端正式環境（Vercel + 補齊 Render/Railway 部署描述檔）**
  - 補齊標準 `render.yaml`（預設新加坡節點 `singapore`）與 `backend/Dockerfile` 確保隨時可一鍵切換至 Render / Railway；同時驗證現行 Vercel Python Function（東京 `hnd1`）載入 `scikit-learn` 後之建置與執行效能。
  - 推送至 GitHub 觸發自動部署，並對公開正式網址執行線上端到端迴歸與資安無金鑰複驗。

---

## Phase V2-6：系統資訊流程架構圖與文件收斂

- [ ] **V2-6.1 產出 V2 完整資訊流程與時間戳因果對齊架構圖（更新 `README.md` / 架構文件）**
  - 繪製從外部公開資料源（SITCA `IN2629` 前十大持股、`IN2201` 規模淨值、TWSE/TPEx 個股與分類指數、TPEx 公債殖利率）→ 離線三軌預計算（`1B` 股數回推 / `1A` 漂移扣除 / `b.` 原始權重 + 6 維閉環）→ `2B`（$t-1$ 與 $t-3\sim t-1$ 嚴格前期展開）→ `3A`（OLS+HAC 雙軌 RidgeCV + 6×6 熱力圖）→ 前端互動視覺化的完整 Mermaid 資訊流程架構圖。
