# Phase 0.5 資料源可行性驗證報告（Data Spike / PoC — 定案：60 個月對齊樣本）

- **執行與定案日期**：2026-12-19（本地執行，無雲端服務依賴、無任何寫死帳密或金鑰）
- **定案樣本區間**：**近 60 個月（`2021-12` ~ `2026-11`）**，兩大資料源月份 100% 對齊、0 缺漏、100% 可由公開官方來源全自動擷取（無須人工補檔）：
  1. **子任務 A**：台灣 10 年期公債殖利率（月底收盤數據，`2021-12` ~ `2026-11` 共 60 個月 / 60 筆）
  2. **子任務 B**：國泰小龍基金（`ACCY14` / ISIN `TW000T3714Y0`）歷史前十大持股（`2021-12` ~ `2026-11` 共 60 個月 / 600 筆）

---

## 一、 子任務 A：台灣 10 年期公債殖利率

### 1. 公開資料源實測比較

| 資料源 | 實測端點 / 機制 | 自動化可行性 | 歷史深度與頻率 | 實測結果與限制說明 |
| :--- | :--- | :---: | :--- | :--- |
| **櫃買中心 TPEx（採用主源）** | `GET /www/zh-tw/bond/govDaily2?date=YYYY/MM/01&fileCode=Curve&response=json`<br>搭配 `/www/zh-tw/api/convertToOds?f=...Curve.YYYYMMDD-C.xls` | **高（免金鑰、無驗證碼）** | 2005/11 ~ 今（每日收盤殖利率曲線） | **唯一可精準取得「月底最後交易日」10 年期指標公債等殖系統成交量加權平均殖利率之官方來源**，同時內附 Cubic B-Spline / Svensson 零息殖利率曲線可作無成交日備援。 |
| **央行統計資料庫 CBC（備援源）** | `GET https://cpx.cbc.gov.tw/API/DataAPI/Get?FileName=EG43M01` | **高（官方開放 JSON API）** | 1987/05 ~ 2026/10（月資料） | 單一 HTTP GET 秒級回傳完整 JSON（欄位 `十年期政府公債次級市場利率`）。惟屬《金融統計月報》月資料（非單日月底收盤），且有約 **1.5 個月發布遞延**（截至 `2026-12-19` 最新僅至 `2026M10`）。 |
| **FRED** | `fredgraph.csv?id=IRLTLT01TWM156N` 等序列測試 | **不可行** | 無資料 | 台灣非 OECD 成員國，FRED 未收錄台灣 10 年期政府公債殖利率官方時間序列。 |

### 2. 定案輸出規格（60 個月對齊版）
- **產出檔案**：`data_poc/tw10y_monthly.csv`（擷取腳本：`data_poc/fetch_tw10y.py`）
- **欄位規格**：`month`, `tw10y_yield_pct`, `tw10y_bps_diff`
- **樣本區間與筆數**：**`2021-12` ~ `2026-11` 共 60 個月（60 筆資料列，0 缺漏）**。
  - 以 `2021-11` 月底殖利率（`0.5529%`）作為差分基準，首筆 `2021-12`（`0.7413%`）具備精確月差 `+18.84` bps，全表無空值。

---

## 二、 子任務 B：國泰小龍基金 (`ACCY14`) 歷史前十大持股

### 1. 各大公開來源實測與反爬蟲／限制分析

| 測試來源 | 實測端點 / 查詢代號 | 自動化穩定度 | 反爬蟲 / 驗證碼 / 頻率限制 | 實際可取得歷史深度與欄位完整性 |
| :--- | :--- | :---: | :--- | :--- |
| **投信投顧公會 SITCA（採用主源）** | `https://www.sitca.org.tw/ROC/Industry/IN2629.aspx`<br>（公司 `A0037 國泰投信` -> `國泰小龍基金`） | **高（唯一可批次抓歷史月明細）** | **無驗證碼（No CAPTCHA）**、免登入。<br>採用 ASP.NET WebForms `__VIEWSTATE` + `__EVENTVALIDATION` 狀態驗證；6 執行緒併發實測無 IP 封鎖或 HTTP 429。 | **線上滾動保留近 61 個月（`2021-11` ~ `2026-11`）**，完美滿足 **60 個月樣本需求**。<br>欄位最完整：含 **`stock_id`（4 碼台股代號）**、`stock_name`、投資金額、`weight_pct`（占淨值比例 %）。 |
| **MoneyDJ 理財網** | `https://www.moneydj.com/funddj/yp/yp013000.djhtm?a=ACCY14` | 中（僅適合單期快照） | 無驗證碼，Big5 編碼靜態 HTML。 | **僅最新 1 個月（`2026-11`）**，無歷史月份切換參數，且**無 `stock_id` 欄位**。 |
| **國泰投信官網** | `https://cwapi.cathaysite.com.tw/api/Fund/GetMainInvestmentInfo?FundCode=14` | 低（無歷史序列） | **具 Header 防護**：未帶 `Origin` 與 `Referer` 直接回傳 **`HTTP 403 Forbidden`**。 | **僅最新 1 個月（`2026/11`）**前十大持股與最新 1 季（`2026/09`）明細，**無 `stock_id` 欄位**；月報 PDF 採固定路徑覆蓋無歷史歸檔。 |
| **基富通 FundRich** | `https://apis.fundrich.com.tw/FRSDataCenter/GetFundDetail`（`CSI002`） | 不可行 | 後端 API 具嚴格 Payload / Token 檢核，直接請求回傳 `Exception`。 | 僅最新一期投資組合快照，無歷史月序列。 |
| **鉅亨網 Anue** | `https://fund.api.cnyes.com/fund/api/v1/search/fund`（`TW000T3714Y0`） | 不可行 | 持股欄位受內部權限保護，回傳 `Token not found (400)`。 | 無公開免 Token 歷史月持股 API。 |

#### SITCA (`IN2629.aspx`) 自動化實作關鍵技術細節（供正式後端開發複用）
1. **兩階段 `AutoPostBack` 狀態綁定**：`IN2629.aspx` 的年月下拉選單 `ddlQ_YM` 設有 `AutoPostBack`。切換歷史月份時須分兩步 POST：
   - **Step 1**：送出 `__EVENTTARGET=ctl00$ContentPlaceHolder1$ddlQ_YM` 與目標 `ddlQ_YM=YYYYMM`，取得該月份綁定之 `__VIEWSTATE` 與 `__EVENTVALIDATION`。
   - **Step 2**：帶入更新後之 ViewState，送出 `rdo1=rbComid`、`ddlQ_Comid=A0037`、`BtnQuery=查詢`，即可 100% 穩定取得該月明細。
2. **公告時程與滾動落庫機制**：依公會規範，每月前十大持股於**次月第 10 個營業日**揭示（截至 `2026-12-19` 最新揭示月份為 `2026-11`）。正式 FastAPI 後端將以近 60 個月為基準初始化本地資料庫，並隨每月更新自動增量寫入保存。

### 2. 定案輸出規格（60 個月對齊版）
- **產出檔案**：`data_poc/accy14_holdings_poc.csv`（擷取腳本：`data_poc/fetch_accy14_holdings.py`）
- **欄位規格**：`month`, `stock_id`, `stock_name`, `weight_pct`
- **樣本區間與筆數**：**`2021-12` ~ `2026-11` 共 60 個連續月份（600 筆持股明細，每月皆完整 10 檔，0 缺漏）**，完整涵蓋 2022 升息熊市至 2023~2026 多空景氣循環，不需任何手動 CSV 補檔即可全自動運作。
