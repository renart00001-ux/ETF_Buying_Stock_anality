# 台股基金／ETF 板塊歸因與左側／右側加減碼預測 — 資料結構與現行計量模型總覽（供統計方法研發討論）

> **用途說明**：本文件與隨附的兩份真實抽樣 CSV（`sample_accy14_panel_62m.csv`、`sample_holdings_raw_accy14.csv`）及現行計量引擎程式碼（`backend/app/regression.py`），用於與 Gemini 深入討論並重新設計更嚴謹的時間序列／計量統計架構。

---

## 一、 現有資料庫全貌總覽（7 張資料表、共 277,377 筆紀錄）

- **資料頻率**：**月頻・月底資料（Monthly End-of-Month）**
- **時間跨度**：
  - 總經與類股指數水準值基準起點：`2021-10`（共 **62 個月**：`2021-10` ～ `2026-11`）
  - 總經與類股指數單月報酬率／變動值（$X_t$）有效區間：**`2021-11` ～ `2026-11`（共 61 個月）**
  - 基金／ETF 前十大持股權重（$W_{s,t}$）有效區間：**`2021-11` ～ `2026-11`（共 61 個月）**
  - 扣除價格漂移後之單月加減碼差分（$Y_{s,t} = \Delta W^{\text{active}}_{s,t}$）有效區間：**`2021-12` ～ `2026-11`（共 60 個月）**
    - 若採 **Lag-1**（$X_{t-1} \to Y_t$）：有效樣本數最高 **$N = 60$**（$X$ 取 `2021-11`～`2026-10` 對齊 $Y$ 之 `2021-12`～`2026-11`）。
    - 若採 **Lag-2** 或 **Lag 1+2**（含 $X_{t-2} \to Y_t$）：有效樣本數最高 **$N = 59$**（$X_{t-2}$ 自 `2021-11` 起算，對應 $Y_t$ 自 `2022-01`～`2026-11`）。

### 7 張資料表規格與筆數總表

| 表名 | 總筆數 | 時間跨度／涵蓋範圍 | 主鍵 / 唯一鍵 | 核心表頭（變數名稱、型別與單位） |
| :--- | :---: | :--- | :--- | :--- |
| **1. `asset_master`**<br>標的字典主表 | **232 筆** | • 主動股票基金 `FUND` (`AA1`)：**164 檔**（月數 1~61，均 50.9 月）<br>• 台股原型 ETF `ETF` (`AH11`)：**68 檔**（月數 5~61，均 45.0 月） | `asset_id` | `asset_id` (代碼, 如 `ACCY14`, `0050`), `asset_type` (`FUND`\|`ETF`), `name_zh`, `short_name_zh`, `company_id`, `company_name`, `sitca_class` (`AA1`\|`AH11`), `sitca_fund_id`, `moneydj_id`, `ticker`, `last_fetched_month`, `total_months` (整數) |
| **2. `holdings_raw`**<br>前十大原始持股明細 | **114,086 筆** | `2021-11` ～ `2026-11`<br>（61 個月 × 各標的每月最多 10 檔） | `id` (索引：`asset_id, month`) | `asset_id`, `month` (`YYYY-MM`), `rank` (`1`~`10`), `stock_id` (台股代號, 如 `2330`), `stock_name`, `sector_code` (映射後之標準產業代碼), `weight` (**占該基金月底淨值比例 `%`**，例如 `9.85` 代表 `9.85%`) |
| **3. `sector_weights_monthly`**<br>核心類股月頻聚合表（**現行 $Y$ 來源**） | **147,541 筆** | `2021-11` ～ `2026-11`<br>（涵蓋 32 個曾出現之產業代碼） | `(asset_id, month, sector_code)` | `asset_id`, `month`, `sector_code`, `total_weight` (該月前十大持股中屬於該產業之權重合計 `%`), `raw_delta_w` ($W_{s,t} - W_{s,t-1}$, 單位 **百分點 `pp`**), `delta_w` (**扣除當月漲跌自然漂移後之近似主動加減碼 $\Delta W^{\text{active}}_{s,t}$**, 單位 **百分點 `pp`**) |
| **4. `macro_and_sectors`**<br>全市場共用月頻因子表（**現行 $X$ 來源**） | **62 筆** | `2021-10` ～ `2026-11`<br>（`2021-10` 為水準基準月；報酬／差分為 `2021-11` 起共 61 筆） | `month` | • **利率因子 (水準 `%` / 月差 `bps`)**：`tw10y_yield`, `tw10y_bps` (台灣10Y公債), `tw_deposit_1y`, `tw_deposit_1y_bps` (一年期定存)<br>• **大盤/全球/匯率/波動因子 (收盤水準 / 單月漲跌幅 `%`)**：`taiex_close`, `taiex_ret` (加權指數), `sox_close`, `sox_ret` (費半), `us_idx_close`, `us_idx_ret` (S&P 500), `dxy_close`, `dxy_ret` (美元指數), `usd_twd_close`, `usd_twd_ret` (+% 為台幣貶值), `vix_close`, `vix_ret` (VIX)<br>• **證交所 34 類產業指數 JSONB**：`sector_closes` (`{sector_code: 點數}`), `sector_returns` (`{sector_code: 單月報酬率 %}`) |
| **5. `asset_performance_monthly`**<br>基金／ETF 月淨值與報酬表 | **11,951 筆** | `2021-11` ～ `2026-11`<br>（232 檔標的） | `(asset_id, month)` | `asset_id`, `month`, `nav` (月底淨值), `monthly_return_pct` (單月報酬率 `%`, 供價格漂移扣除公式分母 $1 + R_{f,t}$ 使用), `cum_index` (累積淨值指數, 起點=100) |
| **6. `stock_sector_map`**<br>上市櫃股票→產業映射表 | **2,383 筆** | 上市 1,060 檔、創新板 31 檔、上櫃 903 檔、ETF 378 檔、其他 11 檔 | `stock_id` | `stock_id`, `stock_name`, `market` (`上市`\|`上櫃`\|`ETF`), `industry_raw`, `sector_code`, `is_post2023_new_sector` (布林值) |
| **7. `preset_factors`**<br>各標的預設核心板塊快取 | **1,122 筆** | 每檔標的依歷史平均暴露排序前 5 大板塊 | `(asset_id, rank)` | `asset_id`, `rank` (`1`~`5`), `factor_code` (如 `SEC_SEMI`), `avg_exposure_weight` (`%`) |

---

## 二、 變數分類字典（共 8 項總經／全球因子 ＋ 34 項證交所產業分類）

### 1. 總經與全球市場因子（8 項，61 個月完整無缺漏 `2021-11` ～ `2026-11`）
| 因子代碼 | 中文名稱 | 分類 | 迴歸代入單位 | 說明 |
| :--- | :--- | :--- | :---: | :--- |
| `TW10Y_BPS` | 台灣10年期公債殖利率變動 | `MACRO_RATE` | `bps` | 櫃買中心（TPEx）月底最後交易日 10 年期指標公債殖利率月差 ($1\% = 100\text{ bps}$) |
| `TW_DEPOSIT_1Y_BPS` | 臺銀/五大行庫一年期定存利率變動 | `MACRO_RATE` | `bps` | 央行統計一年期定存利率月差（階梯式離散跳動，多數月份為 `0 bps`） |
| `TAIEX_RET` | 臺灣加權股價指數 (TAIEX) | `GLOBAL_MKT` | `%` | 證交所加權指數月底收盤單月漲跌幅 |
| `SOX_RET` | 費城半導體指數 (^SOX) | `GLOBAL_MKT` | `%` | 美國費城半導體指數單月漲跌幅 |
| `US_IDX_RET` | 美國標普500指數 (^GSPC) | `GLOBAL_MKT` | `%` | 美國 S&P 500 指數單月漲跌幅 |
| `DXY_RET` | 美元指數 (DXY) | `GLOBAL_MKT` | `%` | ICE 美元指數單月漲跌幅 |
| `USD_TWD_RET` | 美元兌新台幣匯率 (USD/TWD) | `GLOBAL_MKT` | `%` | 月底收盤匯率單月變動率（正值代表美元升／台幣貶） |
| `VIX_RET` | VIX 恐慌指數變動 (^VIX) | `GLOBAL_MKT` | `%` | CBOE VIX 指數單月變動率 |

### 2. 證交所（TWSE）／櫃買（TPEx）標準化產業分類（共 34 類）
- **具備完整 61 個月指數報酬之傳統 30 類**（`is_post2023_new = False`）：
  - **電子八大次產業 + 電子總指數（9 類）**：`SEMI`（半導體業）、`COMP_PERIPH`（電腦及週邊設備業）、`ELEC_PARTS`（電子零組件業）、`OPTO`（光電業）、`COMM_NET`（通信網路業）、`ELEC_DIST`（電子通路業）、`INFO_SVC`（資訊服務業）、`OTHER_ELEC`（其他電子業）、`ELEC_ALL`（電子工業總指數，注意與前八項具高度共線性）
  - **金融與傳產（21 類）**：`FINANCE`（金融保險業）、`SHIPPING`（航運業）、`MACHINERY`（電機機械）、`PLASTICS`（塑膠工業）、`STEEL`（鋼鐵工業）、`TEXTILE`（紡織纖維）、`BIOTECH`（生技醫療業）、`CHEMICAL`（化學工業）、`CHEM_BIO`（化學生技醫療合編指數）、`BUILDING`（建材營造業）、`FOOD`（食品工業）、`CEMENT`（水泥工業）、`CABLE`（電器電纜）、`GLASS`（玻璃陶瓷）、`PAPER`（造紙工業）、`RUBBER`（橡膠工業）、`AUTO`（汽車工業）、`RETAIL`（貿易百貨業）、`TOURISM`（觀光餐旅）、`OIL_GAS`（油電燃氣業）、`OTHER_IND`（其他業）
- **證交所 2023 年 7 月新編 4 類**（`is_post2023_new = True`，**指數報酬僅約 40 個月，未滿 60 個月**）：
  - `GREEN_ENERGY`（綠能環保）、`DIGITAL_CLOUD`（數位雲端）、`SPORTS_LEISURE`（運動休閒）、`HOME_LIVING`（居家生活）

---

## 三、 資料本身的重要統計特性與限制（設計新統計方法時必讀！）

1. **前十大持股截斷效應（Top-10 Truncation / Left-Censoring）**：
   - SITCA 投信投顧公會公開月資料**僅揭露每月「前十大持股（Rank 1 ~ 10）」**，並非基金 100% 全持股明細。
   - 全市場 232 檔標的之前十大持股權重加總（$\sum_{i=1}^{10} w_{i,t}$）全體平均為 **`54.24%`**；以 Benchmark **`國泰小龍基金 (ACCY14)`** 為例，61 個月之前十大合計權重介於 **`40.43%` ～ `61.05%`**（平均 **`53.03%`**）。
   - 剩餘的 $100\% - \sum_{i=1}^{10} w_{i,t}$（在抽樣 CSV 中已算好欄位 `rest_non_top10_and_cash_pct`）實際上是 **「第 11 名以後之中小型持股 ＋ 現金與流動性部位」的混合殘差**。
   - **邊界跳躍雜訊（Threshold Jump Noise）**：第 10 名持股權重通常落在 `2.5%` ～ `3.8%` 附近。當某檔股票實際上只是從 `3.1%`（第 10 名）微調或自然波動至 `2.9%`（掉到第 11 名）時，在觀測到的前十大聚合權重上會表現為 **`3.1% → 0.0%` 的斷崖式跳動**！這會使次要板塊（如 `ACCY14` 偶爾進榜的航運、塑化、鋼鐵、化學）呈現 **大量零值與邊界跳躍（Zero-inflated / Censored jumps）**。

2. **現行價格漂移扣除公式（Drift-Adjusted Active Weight Change）**：
   目前 `sector_weights_monthly.delta_w` 計算式為：
   $$\Delta W^{\text{active}}_{s,t} = W_{s,t} - W_{s,t-1} \cdot \frac{1 + R_{s,t}}{1 + R_{f,t}}$$
   - $W_{s,t}$：$t$ 月底該基金在板塊 $s$ 的前十大聚合權重（%）。
   - $R_{s,t}$：$t$ 月份證交所板塊 $s$ 分類指數單月報酬率（代表若經理人整月完全不買賣，該板塊隨市場漲跌的自然膨脹／縮水幅度）。
   - $R_{f,t}$：$t$ 月份該基金整體淨值（NAV）單月報酬率。

3. **現行計量引擎（`backend/app/regression.py`）做法**：
   - 針對單一基金的前 5 大核心板塊（及 `NON_CORE` 非核心已進榜類股加總）**分別獨立跑單一方程式 OLS**：
     $$Y_{s,t} = \alpha_s + \sum_{j=1}^{K} \beta_{s,j} X_{j, t-1} + \varepsilon_{s,t}$$
   - 標準誤採 **Newey-West HAC**（`cov_type='HAC'`, `maxlags = min(3, max(1, N // 6))`，在 $N=60$ 時 `maxlags=3`）。
   - 共線性診斷採含截距項之**中心化 VIF**（`VIF > 5.0` 標示警告），並以標準化係數 $|\text{Std. }\beta| = |\hat{\beta}_j \cdot \frac{\sigma_{X_j}}{\sigma_Y}|$ 進行跨單位（`bps` vs `%`）影響力排序。

---

## 四、 待與 Gemini 共同研發突破的核心統計問題

1. **嚴格因果時序檢核（No Contemporaneous / No Look-ahead Bias）**：
   - 確認 $Y_t$ 與 $X_{t-k}$（$k \ge 1$）在經濟意義與計算公式上完全沒有同期混染或前視偏誤（包含檢視 $\Delta W^{\text{active}}_{s,t}$ 中使用當期 $R_{s,t}, R_{f,t}$ 扣除自然漂移是否會在誤差項引入與前期／當期報酬之機械性相關）。
2. **多板塊聯立系統（$Y_1, Y_2, Y_3, \dots, Y_{\text{rest}}$ 全景輪動模型）**：
   - 基金各板塊權重與剩餘部位滿足預算限制（加總恆等於 $100\%$）：經理人加碼某板塊必然伴隨減碼另一板塊或動用現金／非前十大部位。
   - 若將各商業類別（電子次產業、金融、航運、傳產…及 `rest_non_top10_and_cash`）視為一組 **$Y_1, Y_2, \dots, Y_M$ 多變量應變數系統**（例如 SUR 看似無關迴歸、Multivariate Regression、Compositional Data / Fractional Logit、或將顯著加減碼離散化為「加碼／持平／減碼」三態 Multinomial / Ordered 模型），如何建模才能在 $N=60$ 的小樣本下穩健得出 **「當前月某總經／類股訊號出現 → 國泰小龍次月傾向加碼 A 類股 ＆ 減碼 B 類股 ＆ 持平現金」** 的聯合推論？
   - 如何妥善處理次要板塊因「前十大截斷」造成的大量 `0%` 與進出榜跳躍雜訊？
3. **解釋變數 $X$ 的非 i.i.d. 時間序列特性與落後期數選擇（Lag Structure：$t-1$, $t-2$, $t-1 \& t-2$, 或累積期）**：
   - $X_t$ 並非 i.i.d.（可能具自我相關、波動叢聚、厚尾或非定態）：應對 $X$ 與殘差執行哪些前置檢定與轉換（如 ADF 單根檢定、Ljung-Box 自相關、標準化／移動平均去噪）？
   - 在總樣本僅 **$N = 59 \sim 60$ 個月** 的自由度限制下，如何科學地決定或篩選 $X$ 的落後期數（Lag-1 vs. Lag-2 vs. Distributed Lag $1+2$ vs. 兩月累積報酬 $R_{t-2 \to t-1}$，或搭配 Lasso / ElasticNet / Ridge / AICc / Rolling Out-of-Sample 驗證）而不發生嚴重過擬合？

---

## 五、 隨附抽樣檔案欄位說明

1. **`sample_accy14_panel_62m.csv`（62 列 × 92 欄，可直接丟進 Gemini 跑 Python 實驗）**：
   - 標的：`ACCY14`（國泰小龍基金），區間 `2021-10` ～ `2026-11`。
   - 欄位結構：
     - 基本與整體部位：`month`, `asset_id`, `fund_nav`, `fund_ret_pct`, `top10_total_weight_pct` (前十大合計%), `rest_non_top10_and_cash_pct` ($100\% - \text{前十大合計}$)
     - 該基金曾持有之 **14 個產業板塊**（依總權重排序：`SEMI`, `ELEC_PARTS`, `COMP_PERIPH`, `OTHER_ELEC`, `COMM_NET`, `OPTO`, `SHIPPING`, `CHEMICAL`, `PLASTICS`, `STEEL`, `AUTO`, `CABLE`, `TOURISM`, `TEXTILE`），每板塊各 3 欄：
       - `W_<SEC>_pct`：當月底前十大聚合權重（`%`）
       - `raw_dW_<SEC>_pp`：未扣漂移原始月差 $W_t - W_{t-1}$（`pp`）
       - `active_dW_<SEC>_pp`：現行扣除價格漂移後近似主動加減碼 $\Delta W^{\text{active}}_{s,t}$（`pp`）
     - 總經與全球因子（10 欄，含殖利率水準與 bps 差分、大盤、費半、標普、美元、匯率、VIX）
     - 證交所全部 **34 類產業分類指數單月報酬率**（`SEC_<CODE>_ret`，單位 `%`）
2. **`sample_holdings_raw_accy14.csv`（610 列 × 6 欄）**：
   - `ACCY14` 在 `2021-11` ～ `2026-11` 共 61 個月、每月 10 檔之原始個股明細（`month, rank, stock_id, stock_name, sector_code, weight_pct`），可用於觀察第 9～10 名進出榜截斷跳躍現象。
