"""
Phase 0.5 PoC - Subtask B:
Automated extraction of historical monthly top-10 holdings for 國泰小龍基金 (ACCY14)
from SITCA (投信投顧公會) official disclosure page IN2629.aspx (基金投資明細-月前十大).

Technical note on SITCA ASP.NET WebForms:
`ddlQ_YM` has AutoPostBack enabled. When `ddlQ_YM` changes from the value stored in
`__VIEWSTATE`, `ddlQ_YM_SelectedIndexChanged` rebinds `ddlQ_Comid` and resets it to
`A0001` (兆豐投信). Therefore, querying any historical month requires:
  1) PostBack `__EVENTTARGET=ctl00$ContentPlaceHolder1$ddlQ_YM` with `ddlQ_YM=<YYYYMM>`
     to obtain the month-bound `__VIEWSTATE` and `__EVENTVALIDATION`.
  2) PostBack `BtnQuery=查詢` with `rdo1=rbComid` and `ddlQ_Comid=A0037` (國泰投信).

Output: data_poc/accy14_holdings_poc.csv
Columns: month, stock_id, stock_name, weight_pct
"""
import csv
import html as html_lib
import http.cookiejar
import json
import os
import re
import ssl
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

OUT_DIR = os.path.dirname(os.path.abspath(__file__))
OUT_CSV = os.path.join(OUT_DIR, "accy14_holdings_poc.csv")
AUDIT_JSON = r"C:\Users\USER.DESKTOP-348GF5P\.gemini\antigravity\brain\5f7a741d-8d59-4dea-9d06-60dd620cd41c\scratch\accy14_audit.json"

SITCA_URL = "https://www.sitca.org.tw/ROC/Industry/IN2629.aspx"

ctx = ssl.create_default_context()
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-TW,zh;q=0.9",
}


def make_opener():
    cj = http.cookiejar.CookieJar()
    return urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=ctx),
        urllib.request.HTTPCookieProcessor(cj),
    )


def extract_hidden(page_html: str) -> dict:
    fields = {}
    for m in re.finditer(r'<input[^>]+type=["\']hidden["\'][^>]*>', page_html, re.I):
        tag = m.group(0)
        nm = re.search(r'name=["\']([^"\']+)["\']', tag)
        vl = re.search(r'value=["\']([^"\']*)["\']', tag)
        if nm:
            fields[nm.group(1)] = html_lib.unescape(vl.group(1)) if vl else ""
    return fields


def get_selected_ym(page_html: str) -> str:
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


def get_initial_months() -> list[str]:
    opener = make_opener()
    req = urllib.request.Request(SITCA_URL, headers=HEADERS)
    with opener.open(req, timeout=25) as resp:
        text = resp.read().decode("utf-8", errors="ignore")
    sel = re.search(
        r'<select[^>]+name=["\']ctl00\$ContentPlaceHolder1\$ddlQ_YM["\'][^>]*>(.*?)</select>',
        text,
        re.S | re.I,
    )
    if not sel:
        raise RuntimeError("Cannot find ddlQ_YM select on SITCA IN2629.aspx")
    months = re.findall(r'<option[^>]*value=["\'](\d{6})["\']', sel.group(1), re.I)
    return sorted(set(months))


def parse_accy14_from_html(page_html: str, ym: str) -> list[dict]:
    trs = re.findall(r"<tr[^>]*>(.*?)</tr>", page_html, re.S | re.I)
    in_target_fund = False
    holdings = []
    month_fmt = f"{ym[:4]}-{ym[4:6]}"

    for tr in trs:
        raw_cells = re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S | re.I)
        cells = [
            html_lib.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", c))).strip()
            for c in raw_cells
        ]
        if not cells:
            continue

        if len(cells) == 10 and cells[1].isdigit():
            fund_name = cells[0]
            if "國泰小龍" in fund_name:
                in_target_fund = True
                holdings.append({
                    "month": month_fmt,
                    "rank": int(cells[1]),
                    "stock_id": cells[3].strip(),
                    "stock_name": cells[4].strip(),
                    "weight_pct": f"{float(cells[9]):.2f}",
                })
            elif in_target_fund:
                break
        elif in_target_fund:
            if cells[0] == "合計":
                break
            if len(cells) == 9 and cells[0].isdigit():
                holdings.append({
                    "month": month_fmt,
                    "rank": int(cells[0]),
                    "stock_id": cells[2].strip(),
                    "stock_name": cells[3].strip(),
                    "weight_pct": f"{float(cells[8]):.2f}",
                })

    holdings.sort(key=lambda x: x["rank"])
    return holdings


def fetch_chunk(ym_list: list[str]) -> dict[str, list[dict]]:
    opener = make_opener()
    with opener.open(urllib.request.Request(SITCA_URL, headers=HEADERS), timeout=25) as resp:
        init_html = resp.read().decode("utf-8", errors="ignore")
    base_hidden = extract_hidden(init_html)
    default_ym = get_selected_ym(init_html)

    post_hdrs = dict(HEADERS)
    post_hdrs.update({
        "Content-Type": "application/x-www-form-urlencoded",
        "Referer": SITCA_URL,
    })

    chunk_results = {}
    for ym in ym_list:
        last_err = None
        for attempt in range(3):
            try:
                cur_hidden = dict(base_hidden)
                # Step 1: If ym != default_ym in base_hidden, do AutoPostBack on ddlQ_YM first
                if ym != default_ym:
                    step1 = dict(cur_hidden)
                    step1.update({
                        "__EVENTTARGET": "ctl00$ContentPlaceHolder1$ddlQ_YM",
                        "__EVENTARGUMENT": "",
                        "ctl00$ContentPlaceHolder1$ddlQ_YM": ym,
                        "ctl00$ContentPlaceHolder1$rdo1": "rbComid",
                        "ctl00$ContentPlaceHolder1$ddlQ_Comid": "A0001",
                    })
                    req1 = urllib.request.Request(
                        SITCA_URL,
                        data=urllib.parse.urlencode(step1).encode("utf-8"),
                        headers=post_hdrs,
                    )
                    with opener.open(req1, timeout=25) as r1:
                        html1 = r1.read().decode("utf-8", errors="ignore")
                    cur_hidden = extract_hidden(html1)

                # Step 2: Query A0037 (國泰投信) for the bound month
                step2 = dict(cur_hidden)
                step2.update({
                    "__EVENTTARGET": "",
                    "__EVENTARGUMENT": "",
                    "ctl00$ContentPlaceHolder1$ddlQ_YM": ym,
                    "ctl00$ContentPlaceHolder1$rdo1": "rbComid",
                    "ctl00$ContentPlaceHolder1$ddlQ_Comid": "A0037",
                    "ctl00$ContentPlaceHolder1$BtnQuery": "查詢",
                })
                req2 = urllib.request.Request(
                    SITCA_URL,
                    data=urllib.parse.urlencode(step2).encode("utf-8"),
                    headers=post_hdrs,
                )
                with opener.open(req2, timeout=30) as r2:
                    html2 = r2.read().decode("utf-8", errors="ignore")

                rows = parse_accy14_from_html(html2, ym)
                if len(rows) == 0:
                    raise RuntimeError(f"0 rows parsed for {ym}")
                chunk_results[ym] = rows
                print(f"[OK] {ym}: {len(rows)} holdings (top1={rows[0]['stock_id']} {rows[0]['stock_name']} {rows[0]['weight_pct']}%)", flush=True)
                time.sleep(0.1)
                break
            except Exception as e:
                last_err = e
                time.sleep(0.8 * (attempt + 1))
                try:
                    with opener.open(urllib.request.Request(SITCA_URL, headers=HEADERS), timeout=25) as r0:
                        h0 = r0.read().decode("utf-8", errors="ignore")
                        base_hidden = extract_hidden(h0)
                        default_ym = get_selected_ym(h0)
                except Exception:
                    pass
        else:
            print(f"[WARN] Failed {ym}: {last_err}", flush=True)
            chunk_results[ym] = []
    return chunk_results


def main():
    all_months = get_initial_months()
    months = all_months[-60:]
    print(f"SITCA IN2629.aspx available: {len(all_months)}, targeting latest 60 months ({months[0]} ~ {months[-1]})", flush=True)

    n_workers = 6
    chunks = [months[i::n_workers] for i in range(n_workers)]
    all_results = {}
    with ThreadPoolExecutor(max_workers=n_workers) as pool:
        futs = [pool.submit(fetch_chunk, ch) for ch in chunks if ch]
        for fut in as_completed(futs):
            all_results.update(fut.result())

    csv_rows = []
    audit = {}
    for ym in sorted(months):
        rows = all_results.get(ym, [])
        audit[ym] = len(rows)
        for r in rows:
            csv_rows.append({
                "month": r["month"],
                "stock_id": r["stock_id"],
                "stock_name": r["stock_name"],
                "weight_pct": r["weight_pct"],
            })

    os.makedirs(OUT_DIR, exist_ok=True)
    with open(OUT_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["month", "stock_id", "stock_name", "weight_pct"])
        writer.writeheader()
        writer.writerows(csv_rows)

    with open(AUDIT_JSON, "w", encoding="utf-8") as f:
        json.dump(audit, f, ensure_ascii=False, indent=2)

    non_10 = {k: v for k, v in audit.items() if v != 10}
    print(f"Wrote {len(csv_rows)} rows across {len(months)} months to {OUT_CSV}", flush=True)
    print("Months with count != 10:", non_10, flush=True)
    if csv_rows:
        print("First row:", csv_rows[0], "Last row:", csv_rows[-1], flush=True)


if __name__ == "__main__":
    main()
