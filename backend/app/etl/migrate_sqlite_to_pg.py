"""
High-speed bulk migration from local SQLite (local_ra.db) to PostgreSQL (Supabase)
using batched multi-row INSERTs (psycopg2.extras.execute_values), compatible with
Row-Level Security (RLS) and non-superuser migration roles.

Security: Reads target PostgreSQL URL strictly from MIGRATE_DATABASE_URL or DATABASE_URL
environment variable. Never hardcodes credentials.
"""
import os
import sqlite3
import time
from pathlib import Path

import psycopg2
from psycopg2.extras import execute_values


BASE_DIR = Path(__file__).resolve().parent.parent.parent
DEFAULT_SQLITE_PATH = BASE_DIR / "local_ra.db"

TABLES_SPEC = [
    (
        "asset_master",
        [
            "asset_id",
            "asset_type",
            "name_zh",
            "short_name_zh",
            "company_id",
            "company_name",
            "sitca_class",
            "sitca_fund_id",
            "sitca_fund_name",
            "moneydj_id",
            "ticker",
            "last_fetched_month",
            "total_months",
        ],
        set(),
        False,
    ),
    (
        "stock_sector_map",
        [
            "stock_id",
            "stock_name",
            "market",
            "industry_raw",
            "sector_code",
            "is_post2023_new_sector",
        ],
        {"is_post2023_new_sector"},
        False,
    ),
    (
        "macro_and_sectors",
        [
            "month",
            "tw10y_yield",
            "tw10y_bps",
            "tw_deposit_1y",
            "tw_deposit_1y_bps",
            "taiex_close",
            "taiex_ret",
            "dxy_close",
            "dxy_ret",
            "sox_close",
            "sox_ret",
            "us_idx_close",
            "us_idx_ret",
            "vix_close",
            "vix_ret",
            "usd_twd_close",
            "usd_twd_ret",
            "sector_closes",
            "sector_returns",
        ],
        set(),
        False,
    ),
    (
        "preset_factors",
        ["id", "asset_id", "rank", "factor_code", "avg_exposure_weight"],
        set(),
        True,
    ),
    (
        "asset_performance_monthly",
        ["id", "asset_id", "month", "nav", "monthly_return_pct", "cum_index"],
        set(),
        True,
    ),
    (
        "sector_weights_monthly",
        [
            "id",
            "asset_id",
            "month",
            "sector_code",
            "total_weight",
            "delta_w",
            "raw_delta_w",
        ],
        set(),
        True,
    ),
    (
        "holdings_raw",
        [
            "id",
            "asset_id",
            "month",
            "rank",
            "stock_id",
            "stock_name",
            "sector_code",
            "weight",
        ],
        set(),
        True,
    ),
]


def _normalize_pg_dsn(raw_url: str) -> str:
    url = raw_url.strip()
    if url.startswith("postgresql+psycopg2://"):
        url = url.replace("postgresql+psycopg2://", "postgresql://", 1)
    elif url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)
    return url


def migrate_all(sqlite_path: Path, pg_url: str) -> None:
    if not sqlite_path.exists():
        raise FileNotFoundError(f"SQLite file not found: {sqlite_path}")

    dsn = _normalize_pg_dsn(pg_url)
    t0 = time.perf_counter()

    sq_conn = sqlite3.connect(str(sqlite_path))
    pg_conn = psycopg2.connect(dsn)

    try:
        with pg_conn:
            with pg_conn.cursor() as cur:
                # Clear in reverse FK order for idempotent re-runs
                table_names = [t[0] for t in reversed(TABLES_SPEC)]
                cur.execute(
                    f"TRUNCATE TABLE {', '.join('public.' + t for t in table_names)} CASCADE;"
                )

                for table_name, cols, bool_cols, has_id_seq in TABLES_SPEC:
                    t_start = time.perf_counter()
                    col_list_sql = ", ".join(cols)
                    rows = sq_conn.execute(
                        f"SELECT {col_list_sql} FROM {table_name}"
                    ).fetchall()

                    bool_indices = {cols.index(bc) for bc in bool_cols}
                    converted_rows = []
                    for row in rows:
                        if bool_indices:
                            out_row = tuple(
                                (bool(val) if val is not None else None)
                                if idx in bool_indices
                                else val
                                for idx, val in enumerate(row)
                            )
                            converted_rows.append(out_row)
                        else:
                            converted_rows.append(row)

                    insert_sql = f"INSERT INTO public.{table_name} ({col_list_sql}) VALUES %s"
                    if converted_rows:
                        execute_values(cur, insert_sql, converted_rows, page_size=4000)

                    if has_id_seq:
                        cur.execute(
                            f"SELECT setval(pg_get_serial_sequence('public.{table_name}', 'id'), "
                            f"COALESCE((SELECT MAX(id) FROM public.{table_name}), 1), true);"
                        )

                    cur.execute(f"SELECT COUNT(*) FROM public.{table_name};")
                    pg_count = cur.fetchone()[0]
                    dt = time.perf_counter() - t_start
                    print(
                        f"[OK] {table_name}: migrated {pg_count:,} / {len(rows):,} rows ({dt:.2f}s)"
                    )
                    if pg_count != len(rows):
                        raise RuntimeError(
                            f"Row count mismatch on {table_name}: expected {len(rows)}, got {pg_count}"
                        )

        total_dt = time.perf_counter() - t0
        print(f"\nAll 7 tables migrated successfully in {total_dt:.2f}s!")
    finally:
        sq_conn.close()
        pg_conn.close()


if __name__ == "__main__":
    target_url = os.getenv("MIGRATE_DATABASE_URL") or os.getenv("DATABASE_URL") or ""
    if not target_url or target_url.startswith("sqlite"):
        raise SystemExit(
            "Error: Please set MIGRATE_DATABASE_URL or DATABASE_URL to a PostgreSQL connection string."
        )
    migrate_all(DEFAULT_SQLITE_PATH, target_url)
