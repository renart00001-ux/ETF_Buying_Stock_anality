# 台股基金／ETF 歷史板塊歸因與動態賽跑分析網頁 (V1 MVP)

支援搜尋全 SITCA 境內台股主動型股票基金（`AA1`）與台股原型股票 ETF（`AH11`，預設 Benchmark：`國泰小龍基金 / ACCY14`），將近 61 個月前十大持股聚合至證交所／櫃買中心核心產業板塊，扣除當月價格自然漂移後得出**近似主動加減碼（$\Delta W^{\text{active}}_{s,t}$）**，再對前一個月（Lag-1）總經與類股因子執行 **OLS + HAC (Newey-West `maxlags=3`)** 穩健迴歸與 **VIF 共線性體檢**，並以 ECharts 動態逐月賽跑折線圖呈現。

---

## 1. 專案結構（Monorepo）

```text
├── .gitignore                 # 嚴格排除 .env、*.db、金鑰與本機快取
├── data_poc/                  # Phase 0.5 資料源可行性驗證產出與報告
├── backend/                   # Python + FastAPI + SQLAlchemy + Pandas + statsmodels
│   ├── .env.example           # 後端環境變數範本（嚴禁填入真實密碼）
│   ├── requirements.txt       # Python 套件鎖定清單
│   ├── app/
│   │   ├── config.py          # 環境變數載入（預設本地 SQLite，雲端可無縫切換 PostgreSQL）
│   │   ├── database.py        # SQLAlchemy 2.0 Engine & Session
│   │   ├── models.py          # 5 大核心資料表 + 淨值與上市櫃產業映射表
│   │   ├── sectors.py         # 證交所/櫃買 34 類產業分類與總經因子字典
│   │   ├── regression.py      # Lag-1 HAC OLS 迴歸、標準化 Beta 排序、中心化 VIF 與賽跑序列
│   │   ├── main.py            # FastAPI 路由與 CORS 白名單防護
│   │   └── etl/seed_all.py    # 全市場離線/初始化資料擷取與聚合灌庫管線
│   └── tests/test_api.py      # API 與計量迴歸自動化測試
└── frontend/                  # React 18 + TypeScript + Vite + Tailwind CSS + ECharts 5
    ├── .env.example           # 前端公開環境變數範本（僅含 VITE_API_BASE_URL）
    └── src/                   # 置頂免責聲明 + 四步驟互動分析介面
```

---

## 2. 本地啟動方式（Phase 1 純本地模式）

### Step A：初始化／更新本地 SQLite 全市場資料庫
```powershell
cd backend
.\.venv\Scripts\python.exe -m app.etl.seed_all
```

### Step B：啟動 FastAPI 後端服務（Port `18741`，僅綁定本機 `127.0.0.1`）
```powershell
cd backend
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 18741 --reload
```

### Step C：啟動 React + Vite 前端開發伺服器（Port `5173`）
```powershell
cd frontend
npm run dev
```

開啟瀏覽器前往 `http://localhost:5173` 即可使用。

---

## 3. 資安紅線規範（Zero-Exposure Policy）
- 所有 `.env`、`*.db` 均已由 `.gitignore` 強制排除，切勿提交任何資料庫連線密碼或 `SUPABASE_SERVICE_ROLE_KEY` 至 Git。
- 前端環境變數（`VITE_*`）會編譯進公開網頁，**僅可放置 `VITE_API_BASE_URL`**，嚴禁放入任何私密金鑰。
