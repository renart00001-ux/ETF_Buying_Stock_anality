"""
Full-Market ETL & Local SQLite / Supabase Database Seeder:
1. Stock -> TWSE/TPEx Sector Mapping (ISIN Listed + OTC + OpenAPI t187ap03_L / t187ap03_O)
2. Macro, Rates, FX, Global & 34 TWSE Sector Monthly Indices (2021-10 ~ 2026-11 = 62 months)
   - TPEx 10Y Govt Bond Yield Curve (month-end trading day + MoM bps)
   - TWSE MI_INDEX (month-end TAIEX + 34 sector closes & % returns)
   - CBC BP01D01 (month-end USD/TWD & % return) & CBC EG2BM01 (1Y Deposit Rate & bps)
   - Yahoo Finance v8 (^SOX, ^GSPC, DXY, ^VIX month-end closes & % returns)
3. SITCA Full-Market AA1 (境內台股主動型股票基金) + AH11 (台股原型股票 ETF):
   - Cross-referenced with MoneyDJ FundDJ codes (e.g. ACCY14) & TWSE/TPEx ETF tickers (e.g. 0050, 0056, 00878)
   - IN2201.aspx (62 months: 2021-10 ~ 2026-11) -> split-adjusted monthly fund returns & NAV
   - IN2629.aspx (61 months: 2021-11 ~ 2026-11) -> monthly top-10 holdings
   - Precomputes `sector_weights_monthly` (drift-adjusted active ΔW & raw ΔW) and `preset_factors`.
"""
import datetime as dt
import gzip
import html as html_lib
import http.cookiejar
import io
import json
import math
import os
import re
import ssl
import threading
import time
import unicodedata
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Optional

from sqlalchemy.orm import Session

from ..database import Base, SessionLocal, engine
from ..models import (
    AssetMaster,
    AssetPerformanceMonthly,
    HoldingsRaw,
    MacroAndSectors,
    PresetFactors,
    SectorWeightsMonthly,
    StockSectorMap,
)
from ..sectors import (
    CHINESE_INDUSTRY_TO_SECTOR,
    SECTOR_CATALOG,
    TWSE_INDEX_NAME_TO_SECTOR,
    TWSE_NUMERIC_TO_SECTOR,
)

ctx = ssl.create_default_context()
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "application/json,text/html,application/xhtml+xml,*/*;q=0.8",
    "Accept-Language": "zh-TW,zh;q=0.9,en-US;q=0.8",
    "Accept-Encoding": "gzip",
}

ETL_CACHE_DIR = Path(__file__).resolve().parent.parent.parent / ".etl_cache"
ETL_CACHE_DIR.mkdir(parents=True, exist_ok=True)


def _read_resp_bytes(resp) -> bytes:
    raw = resp.read()
    if "gzip" in (resp.headers.get("Content-Encoding") or "").lower():
        return gzip.decompress(raw)
    return raw

NS_ODS = {
    "table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0",
    "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
}


def http_get_bytes(url: str, retries: int = 3, timeout: int = 25) -> bytes:
    last_err = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
                return _read_resp_bytes(resp)
        except Exception as e:
            last_err = e
            time.sleep(0.7 * (attempt + 1))
    raise RuntimeError(f"GET failed for {url}: {last_err}")


def generate_months(start_ym: str, end_ym: str) -> list[str]:
    sy, sm = map(int, start_ym.split("-"))
    ey, em = map(int, end_ym.split("-"))
    out = []
    y, m = sy, sm
    while (y, m) <= (ey, em):
        out.append(f"{y:04d}-{m:02d}")
        m += 1
        if m > 12:
            m = 1
            y += 1
    return out


def normalize_fund_key(name: str) -> str:
    """Normalizes fund/ETF Chinese names across SITCA, MoneyDJ, and TWSE for matching."""
    s = unicodedata.normalize("NFKC", html_lib.unescape(name or "")).strip()
    # Strip legal disclaimer parentheses & currency/share-class suffixes (run twice for nested parens)
    for _ in range(2):
        s = re.sub(r"[\(（][^\)）]*(?:本基金|基金之配息|配息可能|收益平準金|配息來源|不配息|台幣|新台幣|累積|級別)[^\)）]*[\)）]", "", s)
    s = re.sub(r"[\(（](?:台幣|新台幣|TWD|A|A類型|不配息)[\)）]", "", s, flags=re.I)
    s = re.sub(r"-(?:新台幣|台幣)?(?:A類型|A不配息|A|不配息|累積型).*$", "", s)
    s = (
        s.replace("證券投資信託基金", "基金")
        .replace("臺灣", "台灣")
        .replace("釆吉", "采吉")
        .replace("兆豐國際", "兆豐")
        .replace(" ", "")
        .replace("　", "")
    )
    s = re.sub(r"[\(（\)）\-_‧・]", "", s)
    return s.upper()


# ==============================================================================
# STEP 1: Stock -> Sector Mapping & ETF Ticker Dictionary
# ==============================================================================
def build_stock_sector_and_etf_maps(db: Session) -> tuple[dict[str, str], dict[str, tuple[str, str]]]:
    """
    Returns:
      - stock_to_sector: {stock_id: sector_code}
      - etf_name_to_ticker: {normalized_name_or_ticker: (ticker, short_name_zh)}
    """
    print("[ETL 1/5] Fetching TWSE & TPEx stock industry mapping + ETF tickers...", flush=True)
    stock_records: dict[str, dict] = {}
    etf_tickers: list[tuple[str, str]] = []

    # 1a. ISIN Listed (strMode=2) & OTC (strMode=4) -> covers Listed, OTC, KY stocks, and ETFs!
    for market_label, mode in [("TWSE", "2"), ("TPEx", "4")]:
        url = f"https://isin.twse.com.tw/isin/C_public.jsp?strMode={mode}"
        try:
            html_txt = http_get_bytes(url, timeout=35).decode("cp950", errors="ignore")
            for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", html_txt, re.S | re.I):
                tds = [
                    html_lib.unescape(re.sub(r"<[^>]+>", "", td)).strip()
                    for td in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S | re.I)
                ]
                if len(tds) < 5 or "\u3000" not in tds[0]:
                    continue
                code, name = [p.strip() for p in tds[0].split("\u3000", 1)]
                mkt_col = tds[3]
                ind_col = tds[4]
                if code.startswith("00") and len(code) <= 6 and not ind_col:
                    etf_tickers.append((code, name))
                    stock_records[code] = {
                        "stock_id": code,
                        "stock_name": name,
                        "market": "ETF",
                        "industry_raw": "ETF",
                        "sector_code": "OTHER_IND",
                    }
                elif re.match(r"^\d{4,6}$", code) and ind_col:
                    sec_code = CHINESE_INDUSTRY_TO_SECTOR.get(ind_col, "OTHER_IND")
                    stock_records[code] = {
                        "stock_id": code,
                        "stock_name": name,
                        "market": mkt_col or market_label,
                        "industry_raw": ind_col,
                        "sector_code": sec_code,
                    }
        except Exception as e:
            print(f"  [WARN] ISIN mode={mode} fetch issue: {e}", flush=True)

    # 1b. Supplement with TWSE OpenAPI t187ap03_L & TPEx OpenAPI mopsfin_t187ap03_O
    try:
        twse_list = json.loads(http_get_bytes("https://openapi.twse.com.tw/v1/opendata/t187ap03_L").decode("utf-8"))
        for item in twse_list:
            cid = str(item.get("公司代號", "")).strip()
            ind_num = str(item.get("產業別", "")).strip().zfill(2)
            if cid and cid not in stock_records:
                sec = TWSE_NUMERIC_TO_SECTOR.get(ind_num, "OTHER_IND")
                stock_records[cid] = {
                    "stock_id": cid,
                    "stock_name": str(item.get("公司簡稱", "")).strip(),
                    "market": "TWSE",
                    "industry_raw": ind_num,
                    "sector_code": sec,
                }
    except Exception as e:
        print(f"  [WARN] TWSE t187ap03_L supplement issue: {e}", flush=True)

    try:
        tpex_list = json.loads(http_get_bytes("https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O").decode("utf-8"))
        for item in tpex_list:
            cid = str(item.get("SecuritiesCompanyCode", "")).strip()
            ind_num = str(item.get("SecuritiesIndustryCode", "")).strip().zfill(2)
            if cid and cid not in stock_records:
                sec = TWSE_NUMERIC_TO_SECTOR.get(ind_num, "OTHER_IND")
                stock_records[cid] = {
                    "stock_id": cid,
                    "stock_name": str(item.get("CompanyAbbreviation", "")).strip(),
                    "market": "TPEx",
                    "industry_raw": ind_num,
                    "sector_code": sec,
                }
    except Exception as e:
        print(f"  [WARN] TPEx t187ap03_O supplement issue: {e}", flush=True)

    db.query(StockSectorMap).delete()
    objs = []
    stock_to_sector: dict[str, str] = {}
    for cid, rec in stock_records.items():
        sec_meta = SECTOR_CATALOG.get(rec["sector_code"])
        is_new = bool(sec_meta and sec_meta["is_post2023_new"])
        objs.append(
            StockSectorMap(
                stock_id=cid,
                stock_name=rec["stock_name"],
                market=rec["market"],
                industry_raw=rec["industry_raw"],
                sector_code=rec["sector_code"],
                is_post2023_new_sector=is_new,
            )
        )
        stock_to_sector[cid] = rec["sector_code"]

    db.bulk_save_objects(objs)
    db.commit()
    print(f"  Saved {len(objs)} stocks/ETFs in StockSectorMap (listed ETFs found: {len(etf_tickers)})", flush=True)

    etf_lookup: dict[str, tuple[str, str]] = {}
    for tk, sname in etf_tickers:
        etf_lookup[tk.upper()] = (tk, sname)
        etf_lookup[normalize_fund_key(sname)] = (tk, sname)
    return stock_to_sector, etf_lookup


# ==============================================================================
# STEP 2: Macro, Rates, FX, Global & TWSE 34 Sector Indices (2021-10 ~ 2026-11)
# ==============================================================================
def _parse_10y_from_tpex_ods(ods_bytes: bytes) -> Optional[float]:
    with zipfile.ZipFile(io.BytesIO(ods_bytes)) as zf:
        xml_data = zf.read("content.xml")
    root = ET.fromstring(xml_data)
    for tr in root.findall(".//table:table-row", NS_ODS)[:12]:
        rvals = []
        for tc in tr.findall("table:table-cell", NS_ODS):
            ps = ["".join(p.itertext()).strip() for p in tc.findall("text:p", NS_ODS)]
            rvals.append(" ".join(p for p in ps if p))
        if len(rvals) >= 3 and re.search(r"(?:^|\b)10\s*年", rvals[1]):
            try:
                v = float(rvals[2].replace("%", "").strip())
                if v > 0:
                    return v
            except ValueError:
                pass
    return None


def _fetch_tpex_month_end_and_10y(ym: str) -> tuple[str, str, Optional[float]]:
    """Returns (ym, yyyymmdd_last_trade_date, tw10y_yield_pct)."""
    y, m = ym.split("-")
    qdate = urllib.parse.quote(f"{y}/{m}/01")
    url = f"https://www.tpex.org.tw/www/zh-tw/bond/govDaily2?date={qdate}&fileCode=Curve&response=json"
    obj = json.loads(http_get_bytes(url).decode("utf-8"))
    rows = obj.get("tables", [{}])[0].get("data", [])
    if not rows:
        raise RuntimeError(f"TPEx returned no rows for {ym}")

    def roc_tuple(s: str):
        pts = [int(x) for x in s.strip().split("/")]
        return (pts[0], pts[1], pts[2])

    sorted_rows = sorted(rows, key=lambda r: roc_tuple(r[0]), reverse=True)
    pts0 = [int(x) for x in sorted_rows[0][0].split("/")]
    last_yyyymmdd = f"{pts0[0] + 1911:04d}{pts0[1]:02d}{pts0[2]:02d}"

    for r in sorted_rows:
        ods_url = "https://www.tpex.org.tw/www" + r[2]
        val = _parse_10y_from_tpex_ods(http_get_bytes(ods_url))
        if val is not None:
            return ym, last_yyyymmdd, val
    return ym, last_yyyymmdd, None


def _fetch_twse_mi_index_for_date(ym: str, yyyymmdd: str) -> tuple[str, Optional[float], dict[str, float]]:
    """Fetches TAIEX close and all TWSE sector index closes on month-end trading date."""
    url = f"https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date={yyyymmdd}&type=IND&response=json"
    obj = json.loads(http_get_bytes(url).decode("utf-8"))
    tables = obj.get("tables", [])
    if not tables:
        return ym, None, {}

    taiex_close: Optional[float] = None
    sec_closes: dict[str, float] = {}
    for tbl in tables:
        for row in tbl.get("data", []):
            if len(row) < 2:
                continue
            idx_name = str(row[0]).strip()
            raw_close = re.sub(r"[^0-9\.\-]", "", str(row[1]))
            if not raw_close or raw_close == "-":
                continue
            try:
                close_val = float(raw_close)
            except ValueError:
                continue
            if idx_name == "發行量加權股價指數":
                taiex_close = close_val
            elif idx_name in TWSE_INDEX_NAME_TO_SECTOR:
                sec_closes[TWSE_INDEX_NAME_TO_SECTOR[idx_name]] = close_val
    return ym, taiex_close, sec_closes


def _fetch_yahoo_monthly_closes(symbol_encoded: str, target_months: list[str]) -> dict[str, float]:
    """Fetches daily closes from Yahoo v8 and takes the last valid trading close of each YYYY-MM."""
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol_encoded}?period1=1630454400&period2=1798675200&interval=1d"
    obj = json.loads(http_get_bytes(url).decode("utf-8"))
    res = obj["chart"]["result"][0]
    timestamps = res.get("timestamp", [])
    closes = res.get("indicators", {}).get("quote", [{}])[0].get("close", [])
    month_end_close: dict[str, float] = {}
    for ts, cl in zip(timestamps, closes):
        if cl is None:
            continue
        d = dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc)
        ym = f"{d.year:04d}-{d.month:02d}"
        month_end_close[ym] = float(cl)
    return {m: month_end_close[m] for m in target_months if m in month_end_close}


def seed_macro_and_sectors(db: Session, start_anchor_ym: str = "2021-10", end_ym: str = "2026-11") -> list[str]:
    """
    Seeds `macro_and_sectors` from `2021-10` to `2026-11` (62 months), so `2021-11` ~ `2026-11`
    (61 months) all have valid 1-month returns / bps changes.
    """
    months_all = generate_months(start_anchor_ym, end_ym)
    print(f"[ETL 2/5] Fetching TPEx 10Y bond yield & month-end trading dates ({months_all[0]} ~ {months_all[-1]})...", flush=True)

    tpex_by_m: dict[str, tuple[str, Optional[float]]] = {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = {pool.submit(_fetch_tpex_month_end_and_10y, m): m for m in months_all}
        for fut in as_completed(futs):
            ym, dt_str, y10 = fut.result()
            tpex_by_m[ym] = (dt_str, y10)

    print(f"[ETL 2/5] Fetching TWSE MI_INDEX TAIEX + 34 sector indices on {len(months_all)} month-end dates...", flush=True)
    twse_by_m: dict[str, tuple[Optional[float], dict[str, float]]] = {}
    # Polite concurrency on TWSE (3 workers with tiny pause to avoid TWSE rate throttle)
    def _twse_job(m: str):
        time.sleep(0.25)
        return _fetch_twse_mi_index_for_date(m, tpex_by_m[m][0])

    with ThreadPoolExecutor(max_workers=3) as pool:
        futs = {pool.submit(_twse_job, m): m for m in months_all}
        for fut in as_completed(futs):
            ym, taiex_c, sec_c = fut.result()
            twse_by_m[ym] = (taiex_c, sec_c)

    print("[ETL 2/5] Fetching CBC USD/TWD (BP01D01) & 1Y Deposit Rate (EG2BM01) + Yahoo Global Indices...", flush=True)
    # CBC BP01D01 daily USD/TWD
    usd_twd_by_m: dict[str, float] = {}
    bp_obj = json.loads(http_get_bytes("https://cpx.cbc.gov.tw/API/DataAPI/Get?FileName=BP01D01").decode("utf-8"))
    for r in bp_obj["data"]["dataSets"]:
        d_str = str(r[0]).strip()
        if len(d_str) == 8 and r[1] not in ("-", "", None):
            ym = f"{d_str[:4]}-{d_str[4:6]}"
            try:
                usd_twd_by_m[ym] = float(r[1])
            except ValueError:
                pass

    # CBC EG2BM01 1Y Deposit Rate
    dep1y_by_m: dict[str, float] = {}
    eg2b_obj = json.loads(http_get_bytes("https://cpx.cbc.gov.tw/API/DataAPI/Get?FileName=EG2BM01").decode("utf-8"))
    for r in eg2b_obj["data"]["dataSets"]:
        p_str = str(r[0]).strip()  # e.g. '2026M10'
        if "M" in p_str and len(r) >= 3 and r[2] not in ("-", "", None):
            y_p, m_p = p_str.split("M")
            ym = f"{int(y_p):04d}-{int(m_p):02d}"
            try:
                dep1y_by_m[ym] = float(r[2])
            except ValueError:
                pass

    # Carry-forward posted 1Y deposit rate if latest month bulletin isn't published yet
    last_dep = None
    for m in months_all:
        if m in dep1y_by_m:
            last_dep = dep1y_by_m[m]
        elif last_dep is not None:
            dep1y_by_m[m] = last_dep

    sox_by_m = _fetch_yahoo_monthly_closes("%5ESOX", months_all)
    gspc_by_m = _fetch_yahoo_monthly_closes("%5EGSPC", months_all)
    dxy_by_m = _fetch_yahoo_monthly_closes("DX-Y.NYB", months_all)
    vix_by_m = _fetch_yahoo_monthly_closes("%5EVIX", months_all)

    def pct_ret(cur: Optional[float], prev: Optional[float]) -> Optional[float]:
        if cur is None or prev is None or abs(prev) < 1e-12:
            return None
        return round((cur / prev - 1.0) * 100.0, 4)

    def bps_chg(cur: Optional[float], prev: Optional[float]) -> Optional[float]:
        if cur is None or prev is None:
            return None
        return round((cur - prev) * 100.0, 2)

    db.query(MacroAndSectors).delete()
    macro_objs = []
    for i, m in enumerate(months_all):
        prev_m = months_all[i - 1] if i > 0 else None
        y10 = tpex_by_m[m][1]
        prev_y10 = tpex_by_m[prev_m][1] if prev_m else None

        dep = dep1y_by_m.get(m)
        prev_dep = dep1y_by_m.get(prev_m) if prev_m else None

        taiex_c, sec_c = twse_by_m.get(m, (None, {}))
        prev_taiex_c, prev_sec_c = twse_by_m.get(prev_m, (None, {})) if prev_m else (None, {})

        sec_rets: dict[str, float] = {}
        for sc, c_val in sec_c.items():
            p_val = prev_sec_c.get(sc)
            r_val = pct_ret(c_val, p_val)
            if r_val is not None:
                sec_rets[sc] = r_val

        macro_objs.append(
            MacroAndSectors(
                month=m,
                tw10y_yield=y10,
                tw10y_bps=bps_chg(y10, prev_y10),
                tw_deposit_1y=dep,
                tw_deposit_1y_bps=bps_chg(dep, prev_dep),
                taiex_close=taiex_c,
                taiex_ret=pct_ret(taiex_c, prev_taiex_c),
                dxy_close=dxy_by_m.get(m),
                dxy_ret=pct_ret(dxy_by_m.get(m), dxy_by_m.get(prev_m) if prev_m else None),
                sox_close=sox_by_m.get(m),
                sox_ret=pct_ret(sox_by_m.get(m), sox_by_m.get(prev_m) if prev_m else None),
                us_idx_close=gspc_by_m.get(m),
                us_idx_ret=pct_ret(gspc_by_m.get(m), gspc_by_m.get(prev_m) if prev_m else None),
                vix_close=vix_by_m.get(m),
                vix_ret=pct_ret(vix_by_m.get(m), vix_by_m.get(prev_m) if prev_m else None),
                usd_twd_close=usd_twd_by_m.get(m),
                usd_twd_ret=pct_ret(usd_twd_by_m.get(m), usd_twd_by_m.get(prev_m) if prev_m else None),
                sector_closes=sec_c,
                sector_returns=sec_rets,
            )
        )

    db.bulk_save_objects(macro_objs)
    db.commit()
    print(f"  Saved {len(macro_objs)} months in MacroAndSectors.", flush=True)
    return months_all[1:]  # 2021-11 ~ 2026-11 (61 months)


# ==============================================================================
# STEP 3: MoneyDJ Fund Dictionary & SITCA Full-Market IN2201 + IN2629
# ==============================================================================
def fetch_moneydj_dictionary() -> dict[str, str]:
    """Returns {normalized_fund_name: moneydj_code} (e.g. '國泰小龍基金' -> 'ACCY14', '元大台灣卓越50基金' -> '0050')."""
    cache_mdj = ETL_CACHE_DIR / "moneydj_dict.json"
    if cache_mdj.exists():
        try:
            cached = json.loads(cache_mdj.read_text(encoding="utf-8"))
            if len(cached) >= 500:
                print(f"[ETL 3/5] Reusing {len(cached)} cached MoneyDJ entries...", flush=True)
                return cached
        except Exception:
            pass
    print("[ETL 3/5] Fetching MoneyDJ FundDJ code dictionary (WtFundlistJS.djjs)...", flush=True)
    mapping: dict[str, str] = {}
    try:
        txt = http_get_bytes("https://www.moneydj.com/funddj/js/WtFundlistJS.djjs").decode("cp950", errors="ignore")
        m = re.search(r"g_TFundList\s*=\s*'([^']+)'", txt)
        if m:
            corps = m.group(1).split(";")
            for corp_block in corps:
                parts = corp_block.split("!")
                for item in parts[1:]:
                    if "," not in item:
                        continue
                    f_code, f_name = item.split(",", 1)
                    f_code = f_code.strip()
                    f_name = f_name.strip()
                    if any(x in f_name for x in ["(美元)", "(人民幣)", "(澳幣)", "(南非幣)", "美元計價"]):
                        continue
                    norm = normalize_fund_key(f_name)
                    if norm and (norm not in mapping or f_code == "ACCY14" or re.match(r"^00\d{2,4}", f_code)):
                        mapping[norm] = f_code
        if mapping:
            cache_mdj.write_text(json.dumps(mapping, ensure_ascii=False), encoding="utf-8")
    except Exception as e:
        print(f"  [WARN] MoneyDJ dictionary issue: {e}", flush=True)
    print(f"  Parsed {len(mapping)} TWD fund entries from MoneyDJ.", flush=True)
    return mapping


def _make_sitca_opener():
    cj = http.cookiejar.CookieJar()
    return urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=ctx),
        urllib.request.HTTPCookieProcessor(cj),
    )


def _extract_hidden(page_html: str) -> dict[str, str]:
    fields = {}
    for m in re.finditer(r'<input[^>]+type=["\']hidden["\'][^>]*>', page_html, re.I):
        tag = m.group(0)
        nm = re.search(r'name=["\']([^"\']+)["\']', tag)
        vl = re.search(r'value=["\']([^"\']*)["\']', tag)
        if nm:
            fields[nm.group(1)] = html_lib.unescape(vl.group(1)) if vl else ""
    return fields


def _get_selected_ym(page_html: str) -> str:
    sel = re.search(
        r'<select[^>]+name=["\']ctl00\$ContentPlaceHolder1\$ddlQ_YM["\'][^>]*>(.*?)</select>',
        page_html,
        re.S | re.I,
    )
    if not sel:
        return ""
    m = re.search(r'<option[^>]*selected[^>]*value=["\'](\d{6})["\']', sel.group(1), re.I)
    if not m:
        m = re.search(r'<option[^>]*value=["\'](\d{6})["\'][^>]*selected', sel.group(1), re.I)
    return m.group(1) if m else ""


def fetch_sitca_in2201_all_months(months_ym: list[str]) -> dict[str, dict[str, dict]]:
    """
    Fetches SITCA IN2201.aspx (monthly NAV, AUM, Units) for AA1 & AH11 across `months_ym` (e.g. 2021-10 ~ 2026-11).
    Uses rbType (AA1 + AH11 only, ~40x smaller than all-company query) + gzip + per-month disk cache.
    """
    u2201 = "https://www.sitca.org.tw/ROC/Industry/IN2201.aspx"
    ym_codes = [m.replace("-", "") for m in months_ym]
    print(f"[ETL 3/5] Fetching SITCA IN2201 monthly NAV & AUM ({ym_codes[0]} ~ {ym_codes[-1]}, {len(ym_codes)} months)...", flush=True)

    prog_lock = threading.Lock()
    prog_done = [0]

    def _parse_2201_rows(res_h: str, month_map: dict[str, dict]):
        tbl_start = res_h.find("類型代號")
        if tbl_start == -1:
            return
        tr_start = res_h.rfind("<tr", 0, tbl_start)
        scan_h = res_h[tr_start:] if tr_start != -1 else res_h[tbl_start:]
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", scan_h, re.S | re.I):
            if "AA1" not in tr and "AH11" not in tr:
                continue
            cells = [
                html_lib.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", c))).strip()
                for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S | re.I)
            ]
            if len(cells) < 11 or cells[0] not in ("AA1", "AH11") or cells[4] != "TWD":
                continue
            try:
                aum = float(cells[5].replace(",", "")) if cells[5] else 0.0
                nav = float(cells[8].replace(",", "")) if cells[8] else 0.0
                units = float(cells[10].replace(",", "")) if cells[10] else 0.0
            except ValueError:
                continue
            if nav <= 0:
                continue
            nkey = normalize_fund_key(cells[2])
            prev = month_map.get(nkey)
            if prev is None or aum > prev["aum"]:
                month_map[nkey] = {
                    "sitca_id": cells[1][:8],
                    "name": cells[2],
                    "class": cells[0],
                    "nav": nav,
                    "aum": aum,
                    "units": units,
                }

    def _worker(chunk: list[str]) -> dict[str, dict[str, dict]]:
        op = None
        base_hid = {}
        def_ym = ""
        post_hdrs = {**HEADERS, "Content-Type": "application/x-www-form-urlencoded", "Referer": u2201}
        out: dict[str, dict[str, dict]] = {}

        for ymc in chunk:
            m_iso = f"{ymc[:4]}-{ymc[4:6]}"
            cache_file = ETL_CACHE_DIR / f"in2201_{ymc}.json"
            if cache_file.exists():
                try:
                    out[m_iso] = json.loads(cache_file.read_text(encoding="utf-8"))
                    with prog_lock:
                        prog_done[0] += 1
                    continue
                except Exception:
                    pass

            if op is None:
                op = _make_sitca_opener()
                with op.open(urllib.request.Request(u2201, headers=HEADERS), timeout=25) as r0:
                    h0 = _read_resp_bytes(r0).decode("utf-8", errors="ignore")
                base_hid = _extract_hidden(h0)
                def_ym = _get_selected_ym(h0)

            for attempt in range(3):
                try:
                    cur_hid = dict(base_hid)
                    if ymc != def_ym:
                        s1 = dict(cur_hid)
                        s1.update({
                            "__EVENTTARGET": "ctl00$ContentPlaceHolder1$ddlQ_YM",
                            "__EVENTARGUMENT": "",
                            "ctl00$ContentPlaceHolder1$ddlQ_YM": ymc,
                            "ctl00$ContentPlaceHolder1$ddlQ_COLUMN": "1",
                            "ctl00$ContentPlaceHolder1$rdo1": "rbComid",
                            "ctl00$ContentPlaceHolder1$ddlQ_Comid": "A0001",
                        })
                        with op.open(
                            urllib.request.Request(u2201, data=urllib.parse.urlencode(s1).encode("utf-8"), headers=post_hdrs),
                            timeout=25,
                        ) as r1:
                            h1 = _read_resp_bytes(r1).decode("utf-8", errors="ignore")
                        cur_hid = _extract_hidden(h1)

                    month_map: dict[str, dict] = {}
                    for cls_c in ("AA1", "AH11"):
                        s2 = dict(cur_hid)
                        s2.update({
                            "__EVENTTARGET": "",
                            "__EVENTARGUMENT": "",
                            "ctl00$ContentPlaceHolder1$ddlQ_YM": ymc,
                            "ctl00$ContentPlaceHolder1$ddlQ_COLUMN": "1",
                            "ctl00$ContentPlaceHolder1$rdo1": "rbType",
                            "ctl00$ContentPlaceHolder1$ddlQ_CLASS": cls_c,
                            "ctl00$ContentPlaceHolder1$BtnQuery": "查詢",
                        })
                        with op.open(
                            urllib.request.Request(u2201, data=urllib.parse.urlencode(s2).encode("utf-8"), headers=post_hdrs),
                            timeout=30,
                        ) as r2:
                            res_h = _read_resp_bytes(r2).decode("utf-8", errors="ignore")
                        _parse_2201_rows(res_h, month_map)

                    if not month_map:
                        # Fallback to all-company query with gzip
                        sf = dict(cur_hid)
                        sf.update({
                            "ctl00$ContentPlaceHolder1$ddlQ_YM": ymc,
                            "ctl00$ContentPlaceHolder1$ddlQ_COLUMN": "1",
                            "ctl00$ContentPlaceHolder1$rdo1": "rbComid",
                            "ctl00$ContentPlaceHolder1$ddlQ_Comid": "",
                            "ctl00$ContentPlaceHolder1$BtnQuery": "查詢",
                        })
                        with op.open(
                            urllib.request.Request(u2201, data=urllib.parse.urlencode(sf).encode("utf-8"), headers=post_hdrs),
                            timeout=40,
                        ) as rf:
                            res_hf = _read_resp_bytes(rf).decode("utf-8", errors="ignore")
                        _parse_2201_rows(res_hf, month_map)

                    out[m_iso] = month_map
                    cache_file.write_text(json.dumps(month_map, ensure_ascii=False), encoding="utf-8")
                    with prog_lock:
                        prog_done[0] += 1
                        if prog_done[0] % 10 == 0 or prog_done[0] == len(ym_codes):
                            print(f"  IN2201 progress: {prog_done[0]}/{len(ym_codes)} months ({ymc}: {len(month_map)} funds)", flush=True)
                    time.sleep(0.05)
                    break
                except Exception as e:
                    time.sleep(0.8 * (attempt + 1))
                    try:
                        with op.open(urllib.request.Request(u2201, headers=HEADERS), timeout=25) as r0:
                            h0 = _read_resp_bytes(r0).decode("utf-8", errors="ignore")
                        base_hid = _extract_hidden(h0)
                        def_ym = _get_selected_ym(h0)
                    except Exception:
                        pass
                    if attempt == 2:
                        print(f"  [WARN] IN2201 {ymc} failed: {e}", flush=True)
        return out

    n_workers = 5
    chunks = [ym_codes[i::n_workers] for i in range(n_workers)]
    nav_all: dict[str, dict[str, dict]] = {}
    with ThreadPoolExecutor(max_workers=n_workers) as pool:
        futs = [pool.submit(_worker, ch) for ch in chunks if ch]
        for fut in as_completed(futs):
            nav_all.update(fut.result())
    print(f"  Fetched IN2201 NAV snapshots for {len(nav_all)} months.", flush=True)
    return nav_all


def _parse_in2629_all_funds(page_html: str) -> dict[str, list[dict]]:
    """Parses ALL funds and their top-10 holdings from a SITCA IN2629.aspx response."""
    tbl_start = page_html.find("基金名稱")
    scan_html = page_html[max(0, tbl_start - 200):] if tbl_start != -1 else page_html
    trs = re.findall(r"<tr[^>]*>(.*?)</tr>", scan_html, re.S | re.I)
    funds: dict[str, list[dict]] = defaultdict(list)
    cur_fund: Optional[str] = None

    for tr in trs:
        cells = [
            html_lib.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", c))).strip()
            for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S | re.I)
        ]
        if not cells:
            continue
        if len(cells) == 10 and cells[1].isdigit():
            cur_fund = cells[0].strip()
            try:
                w = float(cells[9].replace(",", ""))
            except ValueError:
                w = 0.0
            funds[cur_fund].append({
                "rank": int(cells[1]),
                "stock_id": cells[3].strip(),
                "stock_name": cells[4].strip(),
                "weight": w,
            })
        elif cur_fund is not None:
            if cells[0] == "合計":
                cur_fund = None
            elif len(cells) == 9 and cells[0].isdigit():
                try:
                    w = float(cells[8].replace(",", ""))
                except ValueError:
                    w = 0.0
                funds[cur_fund].append({
                    "rank": int(cells[0]),
                    "stock_id": cells[2].strip(),
                    "stock_name": cells[3].strip(),
                    "weight": w,
                })
    return dict(funds)


def fetch_sitca_in2629_full_market() -> tuple[list[str], dict[str, dict[str, list[dict]]], dict[str, str]]:
    """
    Fetches all 61 months (e.g. 2021-11 ~ 2026-11) of SITCA IN2629.aspx for BOTH:
      - AA1 (國內投資股票型)
      - AH11 (國內投資指數股票型_股票型)
    Returns:
      - sorted_months_iso: ['2021-11', ..., '2026-11']
      - holdings_by_fund_month: {sitca_fund_name: {month_iso: [holding_dicts]}}
      - fund_to_class: {sitca_fund_name: 'AA1' | 'AH11'}
    """
    u2629 = "https://www.sitca.org.tw/ROC/Industry/IN2629.aspx"
    cached_yms = sorted({
        m.group(1)
        for p in ETL_CACHE_DIR.glob("in2629_*_AA1.json")
        if (m := re.match(r"in2629_(\d{6})_AA1\.json", p.name))
    })
    if len(cached_yms) >= 61:
        ym_codes = cached_yms[-61:]
    else:
        op0 = _make_sitca_opener()
        with op0.open(urllib.request.Request(u2629, headers=HEADERS), timeout=25) as resp0:
            h0 = _read_resp_bytes(resp0).decode("utf-8", errors="ignore")
        sel = re.search(
            r'<select[^>]+name=["\']ctl00\$ContentPlaceHolder1\$ddlQ_YM["\'][^>]*>(.*?)</select>',
            h0,
            re.S | re.I,
        )
        if not sel:
            raise RuntimeError("Cannot find ddlQ_YM on IN2629.aspx")
        ym_codes = sorted(set(re.findall(r'<option[^>]*value=["\'](\d{6})["\']', sel.group(1), re.I)))[-61:]
    print(f"[ETL 4/5] Fetching SITCA IN2629 full-market AA1 + AH11 holdings across {len(ym_codes)} months ({ym_codes[0]} ~ {ym_codes[-1]})...", flush=True)

    tasks = [(ymc, cls_code) for ymc in ym_codes for cls_code in ("AA1", "AH11")]
    p26_lock = threading.Lock()
    p26_done = [0]

    def _worker(task_slice: list[tuple[str, str]]):
        op = None
        base_hid = {}
        def_ym = ""
        post_hdrs = {**HEADERS, "Content-Type": "application/x-www-form-urlencoded", "Referer": u2629}
        ym_hid_cache: dict[str, dict[str, str]] = {}
        slice_out: list[tuple[str, str, dict[str, list[dict]]]] = []

        for ymc, cls_code in task_slice:
            cfile = ETL_CACHE_DIR / f"in2629_{ymc}_{cls_code}.json"
            if cfile.exists():
                try:
                    slice_out.append((ymc, cls_code, json.loads(cfile.read_text(encoding="utf-8"))))
                    with p26_lock:
                        p26_done[0] += 1
                    continue
                except Exception:
                    pass

            if op is None:
                op = _make_sitca_opener()
                with op.open(urllib.request.Request(u2629, headers=HEADERS), timeout=25) as r_init:
                    init_h = _read_resp_bytes(r_init).decode("utf-8", errors="ignore")
                base_hid = _extract_hidden(init_h)
                def_ym = _get_selected_ym(init_h)
                ym_hid_cache[def_ym] = base_hid

            for attempt in range(3):
                try:
                    if ymc not in ym_hid_cache:
                        s1 = dict(base_hid)
                        s1.update({
                            "__EVENTTARGET": "ctl00$ContentPlaceHolder1$ddlQ_YM",
                            "__EVENTARGUMENT": "",
                            "ctl00$ContentPlaceHolder1$ddlQ_YM": ymc,
                            "ctl00$ContentPlaceHolder1$rdo1": "rbComid",
                            "ctl00$ContentPlaceHolder1$ddlQ_Comid": "A0001",
                        })
                        with op.open(
                            urllib.request.Request(u2629, data=urllib.parse.urlencode(s1).encode("utf-8"), headers=post_hdrs),
                            timeout=25,
                        ) as rr1:
                            r1 = _read_resp_bytes(rr1).decode("utf-8", errors="ignore")
                        ym_hid_cache[ymc] = _extract_hidden(r1)

                    s2 = dict(ym_hid_cache[ymc])
                    s2.update({
                        "__EVENTTARGET": "",
                        "__EVENTARGUMENT": "",
                        "ctl00$ContentPlaceHolder1$ddlQ_YM": ymc,
                        "ctl00$ContentPlaceHolder1$rdo1": "rbClass",
                        "ctl00$ContentPlaceHolder1$ddlQ_Class": cls_code,
                        "ctl00$ContentPlaceHolder1$BtnQuery": "查詢",
                    })
                    with op.open(
                        urllib.request.Request(u2629, data=urllib.parse.urlencode(s2).encode("utf-8"), headers=post_hdrs),
                        timeout=35,
                    ) as rr2:
                        r2 = _read_resp_bytes(rr2).decode("utf-8", errors="ignore")
                    parsed = _parse_in2629_all_funds(r2)
                    if not parsed:
                        raise RuntimeError(f"Empty IN2629 table for {ymc}/{cls_code}")
                    cfile.write_text(json.dumps(parsed, ensure_ascii=False), encoding="utf-8")
                    slice_out.append((ymc, cls_code, parsed))
                    with p26_lock:
                        p26_done[0] += 1
                        if p26_done[0] % 12 == 0 or p26_done[0] == len(tasks):
                            print(f"  IN2629 progress: {p26_done[0]}/{len(tasks)} slices ({ymc}/{cls_code}: {len(parsed)} funds)", flush=True)
                    time.sleep(0.05)
                    break
                except Exception as e:
                    ym_hid_cache.pop(ymc, None)
                    time.sleep(0.8 * (attempt + 1))
                    try:
                        with op.open(urllib.request.Request(u2629, headers=HEADERS), timeout=25) as r_init:
                            init_h = _read_resp_bytes(r_init).decode("utf-8", errors="ignore")
                        base_hid = _extract_hidden(init_h)
                        def_ym = _get_selected_ym(init_h)
                        ym_hid_cache[def_ym] = base_hid
                    except Exception:
                        pass
                    if attempt == 2:
                        print(f"  [WARN] IN2629 failed {ymc}/{cls_code}: {e}", flush=True)
        return slice_out

    n_workers = 6
    month_chunks = [ym_codes[i::n_workers] for i in range(n_workers)]
    worker_slices = [[(ymc, c) for ymc in ch for c in ("AA1", "AH11")] for ch in month_chunks if ch]

    holdings_by_fund_month: dict[str, dict[str, list[dict]]] = defaultdict(dict)
    fund_to_class: dict[str, str] = {}

    with ThreadPoolExecutor(max_workers=n_workers) as pool:
        futs = [pool.submit(_worker, sl) for sl in worker_slices]
        for fut in as_completed(futs):
            for ymc, cls_code, parsed in fut.result():
                m_iso = f"{ymc[:4]}-{ymc[4:6]}"
                for fname, hlist in parsed.items():
                    holdings_by_fund_month[fname][m_iso] = hlist
                    fund_to_class[fname] = cls_code

    sorted_months = [f"{y[:4]}-{y[4:6]}" for y in ym_codes]
    print(f"  Completed IN2629 extraction: {len(holdings_by_fund_month)} distinct funds/ETFs.", flush=True)
    return sorted_months, dict(holdings_by_fund_month), fund_to_class


# ==============================================================================
# STEP 4: Resolve Asset IDs, Compute Active ΔW & Presets, Persist All Tables
# ==============================================================================
WELL_KNOWN_TICKER_HINTS: dict[str, tuple[str, str]] = {
    "元大台灣卓越50基金": ("0050", "元大台灣50"),
    "元大台灣中型100基金": ("0051", "元大中型100"),
    "富邦台灣科技指數基金": ("0052", "富邦科技"),
    "元大台灣電子科技基金": ("0053", "元大電子"),
    "元大台商收成基金": ("0054", "元大台商50"),
    "元大台灣金融基金": ("0055", "元大MSCI金融"),
    "元大台灣高股息基金": ("0056", "元大高股息"),
    "富邦台灣摩根指數股票型基金": ("0057", "富邦摩台"),
    "元大富櫃50基金": ("006201", "元大富櫃50"),
    "元大摩臺基金": ("006203", "元大MSCI台灣"),
    "永豐臺灣加權ETF基金": ("006204", "永豐臺灣加權"),
    "富邦台灣采吉50基金": ("006208", "富邦台50"),
    "兆豐臺灣藍籌30ETF基金": ("00690", "兆豐藍籌30"),
    "富邦臺灣公司治理100基金": ("00692", "富邦公司治理"),
    "臺灣低波動股利精選30基金": ("00701", "國泰股利精選30"),
    "元大台灣高股息低波動ETF基金": ("00713", "元大台灣高息低波"),
    "第一金臺灣工業菁英30ETF基金": ("00728", "第一金工業30"),
    "富邦道瓊臺灣優質高息30ETF基金": ("00730", "富邦臺灣優質高息"),
    "復華富時台灣高股息低波動基金": ("00731", "復華富時高息低波"),
    "富邦臺灣中小A級動能50ETF基金": ("00733", "富邦臺灣中小"),
    "元大臺灣ESG永續ETF基金": ("00850", "元大臺灣ESG永續"),
    "台灣ESG永續高股息ETF基金": ("00878", "國泰永續高股息"),
    "國泰台灣5GPLUS ETF基金": ("00881", "國泰台灣科技龍頭"),
    "國泰台灣科技龍頭ETF基金": ("00881", "國泰台灣科技龍頭"),
    "永豐台灣ESG永續優質ETF基金": ("00888", "永豐台灣ESG"),
    "中國信託臺灣ESG永續關鍵半導體ETF基金": ("00891", "中信關鍵半導體"),
    "富邦台灣核心半導體ETF基金": ("00892", "富邦台灣半導體"),
    "中國信託特選小資高價30ETF基金": ("00894", "中信小資高價30"),
    "中國信託臺灣綠能及電動車ETF基金": ("00896", "中信綠能及電動車"),
    "富邦特選台灣高股息30ETF基金": ("00900", "富邦特選高股息30"),
    "永豐台灣智能車供應鏈ETF基金": ("00901", "永豐智能車供應鏈"),
    "新光臺灣全市場半導體精選30ETF基金": ("00904", "新光臺灣半導體30"),
    "富蘭克林華美臺灣Smart ETF基金": ("00905", "FT臺灣Smart"),
    "永豐台灣優選入息存股ETF基金": ("00907", "永豐優息存股"),
    "中國信託臺灣智慧50ETF基金": ("00912", "中信臺灣智慧50"),
    "兆豐特選台灣晶圓製造ETF基金": ("00913", "兆豐台灣晶圓製造"),
    "凱基台灣優選高股息30ETF基金": ("00915", "凱基優選高股息30"),
    "大華銀台灣優選股利高填息30ETF基金": ("00918", "大華優利高填息30"),
    "群益台灣精選高息ETF基金": ("00919", "群益台灣精選高息"),
    "兆豐台灣產業龍頭存股等權重ETF基金": ("00921", "兆豐龍頭等權重"),
    "國泰台灣領袖50ETF基金": ("00922", "國泰台灣領袖50"),
    "群益台灣ESG低碳50ETF基金": ("00923", "群益台ESG低碳50"),
    "群益台灣半導體收益ETF基金": ("00927", "群益半導體收益"),
    "中國信託上櫃ESG30ETF基金": ("00928", "中信上櫃ESG 30"),
    "復華台灣科技優息ETF基金": ("00929", "復華台灣科技優息"),
    "永豐台灣ESG低碳高息40ETF基金": ("00930", "永豐ESG低碳高息"),
    "兆豐台灣ESG永續高股息等權重ETF基金": ("00932", "兆豐永續高息等權"),
    "中國信託臺灣優選成長高股息ETF基金": ("00934", "中信成長高股息"),
    "野村臺灣創新科技50ETF基金": ("00935", "野村臺灣新科技50"),
    "台新臺灣永續高息中小型ETF基金": ("00936", "台新永續高息中小"),
    "凱基台灣優選30ETF基金": ("00938", "凱基優選30"),
    "統一台灣高息動能ETF基金": ("00939", "統一台灣高息動能"),
    "元大台灣價值高息ETF基金": ("00940", "元大台灣價值高息"),
    "兆豐台灣電子成長高息等權重ETF基金": ("00943", "兆豐電子高息等權"),
    "野村臺灣趨勢動能高股息ETF基金": ("00944", "野村趨勢動能高息"),
    "群益台灣科技高息成長ETF基金": ("00946", "群益科技高息成長"),
    "台新臺灣IC設計動能ETF基金": ("00947", "台新臺灣IC設計"),
    "凱基優選台灣AI50ETF基金": ("00952", "凱基台灣AI 50"),
    "富蘭克林華美臺灣ESG永續高息ETF基金": ("00961", "FT臺灣永續高息"),
}


def compute_and_store_assets(
    db: Session,
    sorted_months: list[str],
    holdings_by_fund_month: dict[str, dict[str, list[dict]]],
    fund_to_class: dict[str, str],
    nav_all: dict[str, dict[str, dict]],
    mdj_dict: dict[str, str],
    etf_lookup: dict[str, tuple[str, str]],
    stock_to_sector: dict[str, str],
):
    print("[ETL 5/5] Aggregating sector weights, drift-adjusted active ΔW, and preset factors...", flush=True)

    # First, merge raw SITCA fund names that share the same normalized key (or renamed ETF ticker like 00881)
    # so disclaimer changes across 2021~2026 unify into a single 61-month continuous asset!
    merged_holdings: dict[str, dict[str, list[dict]]] = defaultdict(dict)
    merged_latest_name: dict[str, tuple[str, str]] = {}  # merge_key -> (latest_month, raw_sitca_name)
    merged_class: dict[str, str] = {}

    for raw_name, m_map in holdings_by_fund_month.items():
        nkey = normalize_fund_key(raw_name)
        cls_c = fund_to_class.get(raw_name, "AA1")
        # Unify renamed ETFs sharing exact same ticker (e.g. 00881 5G+ -> 台灣科技龍頭)
        merge_key = nkey
        if cls_c == "AH11":
            for hk, (tk_h, _) in WELL_KNOWN_TICKER_HINTS.items():
                nhk = normalize_fund_key(hk)
                if nhk in nkey or nkey in nhk:
                    merge_key = f"ETF_TICKER_{tk_h}"
                    break

        for m_iso, hlist in m_map.items():
            merged_holdings[merge_key][m_iso] = hlist
            prev_lat = merged_latest_name.get(merge_key)
            if prev_lat is None or m_iso >= prev_lat[0]:
                merged_latest_name[merge_key] = (m_iso, raw_name)
        merged_class[merge_key] = cls_c

    holdings_by_fund_month = {
        merged_latest_name[mk][1]: mmap for mk, mmap in merged_holdings.items()
    }
    fund_to_class = {
        merged_latest_name[mk][1]: merged_class[mk] for mk in merged_holdings
    }
    print(f"  Unified {len(holdings_by_fund_month)} canonical funds/ETFs after NFKC disclaimer deduplication.", flush=True)

    macro_rows = db.query(MacroAndSectors).order_by(MacroAndSectors.month.asc()).all()
    macro_by_m = {r.month: r for r in macro_rows}

    db.query(PresetFactors).delete()
    db.query(SectorWeightsMonthly).delete()
    db.query(HoldingsRaw).delete()
    db.query(AssetPerformanceMonthly).delete()
    db.query(AssetMaster).delete()
    db.commit()

    used_ids: set[str] = set()
    asset_objs: list[AssetMaster] = []
    perf_objs: list[AssetPerformanceMonthly] = []
    hold_objs: list[HoldingsRaw] = []
    swm_objs: list[SectorWeightsMonthly] = []
    preset_objs: list[PresetFactors] = []

    all_nav_months = sorted(nav_all.keys())

    for idx_f, (sitca_name, month_holdings_map) in enumerate(sorted(holdings_by_fund_month.items())):
        f_months = sorted(month_holdings_map.keys())
        if not f_months:
            continue

        cls_code = fund_to_class.get(sitca_name, "AA1")
        asset_type = "ETF" if cls_code == "AH11" else "FUND"
        norm_key = normalize_fund_key(sitca_name)

        # Match MoneyDJ code & ETF ticker
        mdj_code = mdj_dict.get(norm_key)
        if not mdj_code:
            for mk, mv in mdj_dict.items():
                if len(norm_key) >= 5 and (norm_key in mk or mk in norm_key):
                    mdj_code = mv
                    break

        ticker: Optional[str] = None
        short_name: Optional[str] = None

        # Check well-known ETF hints first
        for hint_k, (tk_h, sn_h) in WELL_KNOWN_TICKER_HINTS.items():
            if normalize_fund_key(hint_k) in norm_key or norm_key in normalize_fund_key(hint_k):
                ticker, short_name = tk_h, sn_h
                break

        if not ticker and asset_type == "ETF":
            if mdj_code and re.match(r"^00\d{2,4}[A-Z]?$", mdj_code):
                ticker = mdj_code
                if ticker in etf_lookup:
                    short_name = etf_lookup[ticker][1]
            if not ticker:
                for ek, (etk, esn) in etf_lookup.items():
                    if len(ek) >= 4 and not ek.startswith("00") and ek in norm_key:
                        ticker, short_name = etk, esn
                        break

        if "國泰小龍" in sitca_name:
            mdj_code = "ACCY14"
            short_name = "國泰小龍基金"

        # Find SITCA 8-digit fund ID from IN2201
        sitca_id = None
        for m_chk in reversed(all_nav_months):
            nav_entry = nav_all.get(m_chk, {}).get(norm_key)
            if nav_entry:
                sitca_id = nav_entry["sitca_id"]
                break

        # Choose clean canonical asset_id
        candidate_id = (ticker if asset_type == "ETF" and ticker else None) or mdj_code or sitca_id or f"FUND_{idx_f+1:03d}"
        base_cand = candidate_id
        suffix_n = 2
        while candidate_id in used_ids:
            candidate_id = f"{base_cand}_{suffix_n}"
            suffix_n += 1
        used_ids.add(candidate_id)

        clean_display_name = re.sub(r"[\(（](?:本基金|基金之配息)[^\)）]*[\)）]", "", sitca_name).strip()
        if not short_name:
            short_name = clean_display_name

        asset_objs.append(
            AssetMaster(
                asset_id=candidate_id,
                asset_type=asset_type,
                name_zh=clean_display_name,
                short_name_zh=short_name,
                sitca_class=cls_code,
                sitca_fund_id=sitca_id,
                sitca_fund_name=sitca_name,
                moneydj_id=mdj_code,
                ticker=ticker,
                last_fetched_month=f_months[-1],
                total_months=len(f_months),
            )
        )

        # Build split-adjusted monthly performance series for this asset
        fund_ret_by_m: dict[str, float] = {}
        cum_idx = 100.0
        prev_nav_info: Optional[dict] = None
        for m_nav in all_nav_months:
            cur_info = nav_all.get(m_nav, {}).get(norm_key)
            m_ret: Optional[float] = None
            nav_val: Optional[float] = cur_info["nav"] if cur_info else None

            if cur_info and prev_nav_info and prev_nav_info["nav"] > 0:
                raw_ratio = cur_info["nav"] / prev_nav_info["nav"]
                # Detect 1-for-k split (e.g. 0050 1-for-4 split where NAV drops ~1/4 and units jump ~4x)
                if raw_ratio < 0.6 and prev_nav_info["units"] > 0 and cur_info["units"] > 0:
                    est_k = round(prev_nav_info["nav"] / cur_info["nav"])
                    unit_jump = cur_info["units"] / prev_nav_info["units"]
                    if 2 <= est_k <= 10 and unit_jump > 0.7 * est_k:
                        raw_ratio = (cur_info["nav"] * est_k) / prev_nav_info["nav"]
                m_ret = round((raw_ratio - 1.0) * 100.0, 4)

            if cur_info:
                prev_nav_info = cur_info

            # Fallback to TAIEX return if NAV missing in a month
            if m_ret is None and m_nav in macro_by_m and macro_by_m[m_nav].taiex_ret is not None:
                m_ret = macro_by_m[m_nav].taiex_ret

            if m_nav >= f_months[0]:
                if m_nav == f_months[0]:
                    cum_idx = 100.0
                elif m_ret is not None:
                    cum_idx = cum_idx * (1.0 + m_ret / 100.0)
                if m_ret is not None:
                    fund_ret_by_m[m_nav] = m_ret
                perf_objs.append(
                    AssetPerformanceMonthly(
                        asset_id=candidate_id,
                        month=m_nav,
                        nav=nav_val,
                        monthly_return_pct=m_ret,
                        cum_index=round(cum_idx, 4),
                    )
                )

        # Store raw holdings & aggregate sector weights per month
        # Aggressive binary rule: stocks not in top-10 in month t have weight 0.0
        sec_weights_by_m: dict[str, dict[str, float]] = {}
        active_sectors_in_fund: set[str] = set()

        for m in f_months:
            h_list = month_holdings_map[m]
            m_sec_sum: dict[str, float] = defaultdict(float)
            for h in h_list:
                sid = h["stock_id"]
                sec_code = stock_to_sector.get(sid)
                if not sec_code:
                    # Handle foreign/bond/ETF/KY codes gracefully
                    m_digits = re.match(r"^(\d{4,6})", sid)
                    if m_digits and m_digits.group(1) in stock_to_sector:
                        sec_code = stock_to_sector[m_digits.group(1)]
                    else:
                        sec_code = "OTHER_IND"
                w_val = float(h["weight"])
                m_sec_sum[sec_code] += w_val
                active_sectors_in_fund.add(sec_code)
                hold_objs.append(
                    HoldingsRaw(
                        asset_id=candidate_id,
                        month=m,
                        rank=h["rank"],
                        stock_id=sid,
                        stock_name=h["stock_name"],
                        sector_code=sec_code,
                        weight=round(w_val, 4),
                    )
                )
            sec_weights_by_m[m] = dict(m_sec_sum)

        # Compute raw ΔW and drift-adjusted active ΔW across consecutive months for every sector touched by this fund
        sec_avg_exposure: dict[str, float] = {}
        for sec_code in sorted(active_sectors_in_fund):
            total_exp = 0.0
            for i, m in enumerate(f_months):
                w_t = round(sec_weights_by_m[m].get(sec_code, 0.0), 4)
                total_exp += w_t
                if i == 0:
                    swm_objs.append(
                        SectorWeightsMonthly(
                            asset_id=candidate_id,
                            month=m,
                            sector_code=sec_code,
                            total_weight=w_t,
                            delta_w=None,
                            raw_delta_w=None,
                        )
                    )
                else:
                    prev_m = f_months[i - 1]
                    w_prev = round(sec_weights_by_m[prev_m].get(sec_code, 0.0), 4)
                    raw_dw = round(w_t - w_prev, 4)

                    m_macro = macro_by_m.get(m)
                    r_sec_pct = None
                    if m_macro and m_macro.sector_returns:
                        r_sec_pct = m_macro.sector_returns.get(sec_code)
                    if r_sec_pct is None and m_macro:
                        r_sec_pct = m_macro.taiex_ret
                    r_sec = (r_sec_pct or 0.0) / 100.0

                    r_fund_pct = fund_ret_by_m.get(m)
                    if r_fund_pct is None and m_macro:
                        r_fund_pct = m_macro.taiex_ret
                    r_fund = (r_fund_pct or 0.0) / 100.0

                    denom = (1.0 + r_fund) if abs(1.0 + r_fund) > 1e-6 else 1.0
                    drifted_w_prev = w_prev * ((1.0 + r_sec) / denom)
                    active_dw = round(w_t - drifted_w_prev, 4)

                    swm_objs.append(
                        SectorWeightsMonthly(
                            asset_id=candidate_id,
                            month=m,
                            sector_code=sec_code,
                            total_weight=w_t,
                            delta_w=active_dw,
                            raw_delta_w=raw_dw,
                        )
                    )
            sec_avg_exposure[sec_code] = total_exp / len(f_months)

        # Rank core sectors by average exposure weight (exclude post-2023 new sectors without 60m index from top presets if possible)
        ranked_sectors = sorted(
            [
                (sc, avg_w)
                for sc, avg_w in sec_avg_exposure.items()
                if avg_w >= 0.5 and not SECTOR_CATALOG.get(sc, {}).get("is_post2023_new", False)
            ],
            key=lambda kv: kv[1],
            reverse=True,
        )[:5]

        for r_idx, (sc, avg_w) in enumerate(ranked_sectors, start=1):
            preset_objs.append(
                PresetFactors(
                    asset_id=candidate_id,
                    rank=r_idx,
                    factor_code=f"SEC_{sc}",
                    avg_exposure_weight=round(avg_w, 2),
                )
            )

    db.bulk_save_objects(asset_objs)
    db.commit()
    db.bulk_save_objects(perf_objs)
    db.bulk_save_objects(hold_objs)
    db.bulk_save_objects(swm_objs)
    db.bulk_save_objects(preset_objs)
    db.commit()
    print(
        f"[ETL DONE] Seeded {len(asset_objs)} assets, {len(hold_objs)} raw holdings, "
        f"{len(swm_objs)} sector-month rows, {len(preset_objs)} preset factors!",
        flush=True,
    )


def run_full_seed(force_refresh_macro: bool = False):
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        existing_stocks = db.query(StockSectorMap).count()
        existing_macro = db.query(MacroAndSectors).count()

        if not force_refresh_macro and existing_stocks >= 1500:
            print(f"[ETL 1/5] Reusing {existing_stocks} cached StockSectorMap entries from DB...", flush=True)
            rows_s = db.query(StockSectorMap).all()
            stock_to_sector = {r.stock_id: r.sector_code for r in rows_s}
            etf_lookup: dict[str, tuple[str, str]] = {}
            for r in rows_s:
                if r.market == "ETF" and r.stock_name:
                    etf_lookup[r.stock_id.upper()] = (r.stock_id, r.stock_name)
                    etf_lookup[normalize_fund_key(r.stock_name)] = (r.stock_id, r.stock_name)
        else:
            stock_to_sector, etf_lookup = build_stock_sector_and_etf_maps(db)

        if not force_refresh_macro and existing_macro >= 61:
            print(f"[ETL 2/5] Reusing {existing_macro} cached MacroAndSectors months from DB...", flush=True)
            m_rows = db.query(MacroAndSectors.month).order_by(MacroAndSectors.month.asc()).all()
            sorted_61 = [r[0] for r in m_rows][1:]
        else:
            sorted_61 = seed_macro_and_sectors(db, start_anchor_ym="2021-10", end_ym="2026-11")

        mdj_dict = fetch_moneydj_dictionary()
        nav_months = generate_months("2021-10", sorted_61[-1])
        nav_all = fetch_sitca_in2201_all_months(nav_months)
        sitca_months, holdings_by_fund_month, fund_to_class = fetch_sitca_in2629_full_market()
        compute_and_store_assets(
            db=db,
            sorted_months=sitca_months,
            holdings_by_fund_month=holdings_by_fund_month,
            fund_to_class=fund_to_class,
            nav_all=nav_all,
            mdj_dict=mdj_dict,
            etf_lookup=etf_lookup,
            stock_to_sector=stock_to_sector,
        )
    finally:
        db.close()


if __name__ == "__main__":
    run_full_seed()
