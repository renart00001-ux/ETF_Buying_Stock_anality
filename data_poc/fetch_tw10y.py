"""
Phase 0.5 PoC - Subtask A:
Fetch 60 months (2021-12 ~ 2026-11) of month-end Taiwan 10-Year Government Bond Yield
from Taipei Exchange (TPEx) official daily Government Bond Yield Curve (公債殖利率曲線),
with anchor month 2021-11 used to compute 2021-12's MoM bps change.

Output: data_poc/tw10y_monthly.csv
Columns: month, tw10y_yield_pct, tw10y_bps_diff
"""
import csv
import io
import json
import os
import re
import ssl
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed

OUT_DIR = os.path.dirname(os.path.abspath(__file__))
OUT_CSV = os.path.join(OUT_DIR, "tw10y_monthly.csv")
AUDIT_JSON = r"C:\Users\USER.DESKTOP-348GF5P\.gemini\antigravity\brain\5f7a741d-8d59-4dea-9d06-60dd620cd41c\scratch\tw10y_audit.json"

ctx = ssl.create_default_context()
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "application/json,text/html,*/*;q=0.8",
}

NS = {
    "table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0",
    "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
}


def http_get_bytes(url: str, retries: int = 3) -> bytes:
    last_err = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=25, context=ctx) as resp:
                return resp.read()
        except Exception as e:
            last_err = e
            time.sleep(0.6 * (attempt + 1))
    raise RuntimeError(f"Failed GET {url}: {last_err}")


def parse_10y_from_ods(ods_bytes: bytes) -> dict:
    with zipfile.ZipFile(io.BytesIO(ods_bytes)) as zf:
        xml_data = zf.read("content.xml")
    root = ET.fromstring(xml_data)
    rows = []
    for tr in root.findall(".//table:table-row", NS):
        rvals = []
        for tc in tr.findall("table:table-cell", NS):
            rep = int(tc.attrib.get("{urn:oasis:names:tc:opendocument:xmlns:table:1.0}number-columns-repeated", "1"))
            ps = ["".join(p.itertext()).strip() for p in tc.findall("text:p", NS)]
            val = " ".join(p for p in ps if p)
            if rep <= 15:
                rvals.extend([val] * rep)
            elif val:
                rvals.append(val)
        while rvals and not rvals[-1]:
            rvals.pop()
        if rvals:
            rows.append(rvals)

    # 1. Primary: 10年(Year) benchmark EBTS volume-weighted average yield
    bench_yield = None
    bond_code = None
    residual_yr = None
    for r in rows[:10]:
        if len(r) >= 3 and re.search(r"(?:^|\b)10\s*年", r[1]):
            raw_v = r[2].replace("%", "").strip()
            try:
                val = float(raw_v)
                if val > 0:
                    bench_yield = val
                    bond_code = r[0].strip()
                    residual_yr = r[3].strip() if len(r) >= 4 else ""
                    break
            except ValueError:
                pass

    # 2. Secondary check: Cubic B-Spline fitted 10Y spot rate (tenor == '10')
    spline_10y = None
    for r in rows[8:]:
        if len(r) >= 2 and r[0].strip() == "10":
            raw_s = r[1].replace("%", "").strip()
            try:
                spline_10y = float(raw_s)
                break
            except ValueError:
                pass

    return {
        "bench_yield": bench_yield,
        "spline_10y": spline_10y,
        "bond_code": bond_code,
        "residual_yr": residual_yr,
    }


def fetch_single_month(ym: str) -> dict:
    y, m = ym.split("-")
    qdate = urllib.parse.quote(f"{y}/{m}/01")
    list_url = f"https://www.tpex.org.tw/www/zh-tw/bond/govDaily2?date={qdate}&fileCode=Curve&response=json"
    obj = json.loads(http_get_bytes(list_url).decode("utf-8"))
    data_rows = obj.get("tables", [{}])[0].get("data", [])
    if not data_rows:
        return {"month": ym, "ok": False, "error": "No daily rows in month"}

    # Sort descending by ROC date string (e.g. '115/11/30' > '115/11/02', '107/09/28' > '107/09/03')
    def roc_to_tuple(roc_str: str):
        parts = [int(p) for p in roc_str.strip().split("/")]
        return (parts[0], parts[1], parts[2])

    sorted_days = sorted(data_rows, key=lambda r: roc_to_tuple(r[0]), reverse=True)

    # Try latest trading day of month; if benchmark 10Y had 0 trade that day, walk back to latest valid trade day in month
    used_fallback_day = False
    for idx, day_row in enumerate(sorted_days):
        roc_date, xls_path, ods_rel = day_row[0], day_row[1], day_row[2]
        ods_url = "https://www.tpex.org.tw/www" + ods_rel
        parsed = parse_10y_from_ods(http_get_bytes(ods_url))
        if parsed["bench_yield"] is not None:
            parts = [int(p) for p in roc_date.split("/")]
            iso_date = f"{parts[0] + 1911:04d}-{parts[1]:02d}-{parts[2]:02d}"
            return {
                "month": ym,
                "ok": True,
                "trade_date": iso_date,
                "is_last_trading_day": (idx == 0),
                "days_walked_back": idx,
                "yield_pct": parsed["bench_yield"],
                "spline_10y": parsed["spline_10y"],
                "bond_code": parsed["bond_code"],
                "residual_yr": parsed["residual_yr"],
            }
        used_fallback_day = True

    # If entire month had no benchmark trade, use last trading day's Cubic B-Spline 10Y
    day_row = sorted_days[0]
    ods_url = "https://www.tpex.org.tw/www" + day_row[2]
    parsed = parse_10y_from_ods(http_get_bytes(ods_url))
    parts = [int(p) for p in day_row[0].split("/")]
    iso_date = f"{parts[0] + 1911:04d}-{parts[1]:02d}-{parts[2]:02d}"
    return {
        "month": ym,
        "ok": parsed["spline_10y"] is not None,
        "trade_date": iso_date,
        "is_last_trading_day": True,
        "used_spline": True,
        "yield_pct": parsed["spline_10y"],
        "bond_code": "CubicB-Spline-10Y",
    }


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


def main():
    # Include 2021-11 as anchor month so 2021-12 has exact MoM bps diff (60-month aligned window)
    all_months = generate_months("2021-11", "2026-11")
    print(f"Fetching {len(all_months)} months ({all_months[0]} ~ {all_months[-1]}) from TPEx...")

    results = {}
    with ThreadPoolExecutor(max_workers=5) as pool:
        futs = {pool.submit(fetch_single_month, ym): ym for ym in all_months}
        for fut in as_completed(futs):
            ym = futs[fut]
            res = fut.result()
            results[ym] = res

    ordered = [results[ym] for ym in all_months]
    failed = [r["month"] for r in ordered if not r.get("ok")]
    print("Failed months:", failed)

    target_months = generate_months("2021-12", "2026-11")
    csv_rows = []
    for ym in target_months:
        cur = results[ym]
        idx = all_months.index(ym)
        prev = results[all_months[idx - 1]]
        cur_y = cur["yield_pct"]
        prev_y = prev["yield_pct"]
        bps_diff = round((cur_y - prev_y) * 100.0, 2) if (cur_y is not None and prev_y is not None) else ""
        csv_rows.append({
            "month": ym,
            "tw10y_yield_pct": f"{cur_y:.4f}",
            "tw10y_bps_diff": f"{bps_diff:.2f}" if bps_diff != "" else "",
        })

    os.makedirs(OUT_DIR, exist_ok=True)
    with open(OUT_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["month", "tw10y_yield_pct", "tw10y_bps_diff"])
        writer.writeheader()
        writer.writerows(csv_rows)

    with open(AUDIT_JSON, "w", encoding="utf-8") as f:
        json.dump(ordered, f, ensure_ascii=False, indent=2)

    walked = [r for r in ordered if r.get("days_walked_back", 0) > 0]
    splined = [r for r in ordered if r.get("used_spline")]
    print(f"Wrote {len(csv_rows)} rows to {OUT_CSV}")
    print(f"First row: {csv_rows[0]}, Last row: {csv_rows[-1]}")
    print(f"Walked-back trade days count: {len(walked)}, Spline fallback count: {len(splined)}")
    if walked:
        print("Walked sample:", [(r['month'], r['trade_date'], r['days_walked_back']) for r in walked[:10]])


if __name__ == "__main__":
    main()
