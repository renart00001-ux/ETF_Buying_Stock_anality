from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_health_and_factors():
    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    data_h = r_health.json()
    assert data_h["status"] == "ok"
    assert data_h["seeded_assets"] >= 100

    r_fac = client.get("/api/factors")
    assert r_fac.status_code == 200
    facs = r_fac.json()
    codes = {f["code"] for f in facs}
    assert "TW10Y_BPS" in codes
    assert "TAIEX_RET" in codes
    assert "SEC_SEMI" in codes


def test_search_benchmark_accy14_and_etf_0050():
    # Exact code ACCY14
    r1 = client.get("/api/assets/search", params={"q": "ACCY14"})
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["asset"]["asset_id"] == "ACCY14"
    assert "國泰小龍" in d1["asset"]["name_zh"]
    assert d1["asset"]["effective_regression_months"] == 60
    assert 6 <= len(d1["default_selected_factors"]) <= 8

    # Chinese fuzzy search
    r2 = client.get("/api/assets/search", params={"q": "國泰小龍"})
    assert r2.status_code == 200
    assert r2.json()["asset"]["asset_id"] == "ACCY14"

    # Prototype ETFs 0050, 0056, 00878, 00919, 00929
    for tk in ("0050", "0056", "00878", "00919", "00929"):
        r_etf = client.get("/api/assets/search", params={"q": tk})
        assert r_etf.status_code == 200, f"Failed search for {tk}"
        assert r_etf.json()["asset"]["asset_id"] == tk
        assert r_etf.json()["asset"]["asset_type"] == "ETF"
    # Verify 0056 and 00878 have full 60 effective regression months after NFKC deduplication
    assert client.get("/api/assets/search", params={"q": "0056"}).json()["asset"]["effective_regression_months"] == 60
    assert client.get("/api/assets/search", params={"q": "00878"}).json()["asset"]["effective_regression_months"] == 60

    # Nonexistent asset -> 404 with exact spec message
    r404 = client.get("/api/assets/search", params={"q": "NONEXISTENT_FUND_XYZ999"})
    assert r404.status_code == 404
    assert "查無此基金／ETF" in r404.json()["detail"]


def test_regression_run_and_vif_and_race_payload():
    r_search = client.get("/api/assets/search", params={"q": "ACCY14"})
    default_factors = r_search.json()["default_selected_factors"]

    r_reg = client.post(
        "/api/regression/run",
        json={
            "asset_id": "ACCY14",
            "target_sector": "ALL_TOP",
            "factors": default_factors,
            "include_non_core": True,
        },
    )
    assert r_reg.status_code == 200
    body = r_reg.json()
    assert body["asset_id"] == "ACCY14"
    assert len(body["sector_results"]) >= 3

    first_sec = body["sector_results"][0]
    assert first_sec["sample_size"] == 60
    coeffs = first_sec["coefficients"]
    assert len(coeffs) == len(default_factors)

    # Verify sorted by |std_beta| descending
    abs_std_betas = [abs(c["std_beta"]) for c in coeffs]
    assert abs_std_betas == sorted(abs_std_betas, reverse=True)

    # Verify race chart timeline alignment
    race = body["race_chart"]
    assert len(race["months"]) == 61
    assert len(race["asset_index_values"]) == 61
    assert "TW10Y_BPS" in race["factors"]
    assert all(v is not None and v > 0 for v in race["factors"]["TW10Y_BPS"]["index_values"])

    # Validation: >10 factors rejected with 422
    r_too_many = client.post(
        "/api/regression/run",
        json={
            "asset_id": "ACCY14",
            "factors": [
                "TW10Y_BPS", "TAIEX_RET", "SOX_RET", "US_IDX_RET", "DXY_RET",
                "USD_TWD_RET", "VIX_RET", "SEC_SEMI", "SEC_COMP_PERIPH", "SEC_ELEC_PARTS", "SEC_FINANCE"
            ],
        },
    )
    assert r_too_many.status_code == 422
