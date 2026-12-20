from sqlalchemy import Boolean, Float, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


class AssetMaster(Base):
    """1. asset_master — 標的字典與快取狀態表"""
    __tablename__ = "asset_master"

    asset_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    asset_type: Mapped[str] = mapped_column(String(16), nullable=False, index=True)  # 'FUND' | 'ETF'
    name_zh: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    short_name_zh: Mapped[str] = mapped_column(String(128), nullable=True, index=True)
    company_id: Mapped[str] = mapped_column(String(16), nullable=True)
    company_name: Mapped[str] = mapped_column(String(64), nullable=True)
    sitca_class: Mapped[str] = mapped_column(String(16), nullable=True)  # 'AA1' | 'AH11'
    sitca_fund_id: Mapped[str] = mapped_column(String(32), nullable=True, index=True)
    sitca_fund_name: Mapped[str] = mapped_column(String(255), nullable=True, index=True)
    moneydj_id: Mapped[str] = mapped_column(String(32), nullable=True, index=True)
    ticker: Mapped[str] = mapped_column(String(16), nullable=True, index=True)
    last_fetched_month: Mapped[str] = mapped_column(String(7), nullable=True)
    total_months: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class HoldingsRaw(Base):
    """2. holdings_raw — 歷史前十大原始持股明細"""
    __tablename__ = "holdings_raw"
    __table_args__ = (
        Index("ix_holdings_asset_month", "asset_id", "month"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    asset_id: Mapped[str] = mapped_column(String(32), ForeignKey("asset_master.asset_id", ondelete="CASCADE"), nullable=False)
    month: Mapped[str] = mapped_column(String(7), nullable=False)
    rank: Mapped[int] = mapped_column(Integer, nullable=True)
    stock_id: Mapped[str] = mapped_column(String(32), nullable=False)
    stock_name: Mapped[str] = mapped_column(String(128), nullable=True)
    sector_code: Mapped[str] = mapped_column(String(32), nullable=False)
    weight: Mapped[float] = mapped_column(Float, nullable=False)


class SectorWeightsMonthly(Base):
    """3. sector_weights_monthly — 核心類股月頻聚合表（供迴歸直讀）"""
    __tablename__ = "sector_weights_monthly"
    __table_args__ = (
        UniqueConstraint("asset_id", "month", "sector_code", name="uq_sector_weight_asset_month_sec"),
        Index("ix_swm_asset_sector", "asset_id", "sector_code"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    asset_id: Mapped[str] = mapped_column(String(32), ForeignKey("asset_master.asset_id", ondelete="CASCADE"), nullable=False)
    month: Mapped[str] = mapped_column(String(7), nullable=False)
    sector_code: Mapped[str] = mapped_column(String(32), nullable=False)
    total_weight: Mapped[float] = mapped_column(Float, nullable=False)
    # delta_w 為定案之「扣除當月漲跌幅漂移後之近似主動加減碼 (pp)」
    delta_w: Mapped[float] = mapped_column(Float, nullable=True)
    # raw_delta_w 保留原始權重差 W_t - W_{t-1} (pp) 供對照檢視
    raw_delta_w: Mapped[float] = mapped_column(Float, nullable=True)


class PresetFactors(Base):
    """4. preset_factors — 各標的預設核心類股與預設因子快取"""
    __tablename__ = "preset_factors"
    __table_args__ = (
        UniqueConstraint("asset_id", "rank", name="uq_preset_asset_rank"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    asset_id: Mapped[str] = mapped_column(String(32), ForeignKey("asset_master.asset_id", ondelete="CASCADE"), nullable=False, index=True)
    rank: Mapped[int] = mapped_column(Integer, nullable=False)
    factor_code: Mapped[str] = mapped_column(String(32), nullable=False)
    avg_exposure_weight: Mapped[float] = mapped_column(Float, nullable=False)


class MacroAndSectors(Base):
    """5. macro_and_sectors — 全市場共用月頻因子表"""
    __tablename__ = "macro_and_sectors"

    month: Mapped[str] = mapped_column(String(7), primary_key=True)
    # 台灣利率與匯率、大盤、全球因子（報酬率 % 或變動值 bps）
    tw10y_yield: Mapped[float] = mapped_column(Float, nullable=True)
    tw10y_bps: Mapped[float] = mapped_column(Float, nullable=True)
    tw_deposit_1y: Mapped[float] = mapped_column(Float, nullable=True)
    tw_deposit_1y_bps: Mapped[float] = mapped_column(Float, nullable=True)
    taiex_close: Mapped[float] = mapped_column(Float, nullable=True)
    taiex_ret: Mapped[float] = mapped_column(Float, nullable=True)
    dxy_close: Mapped[float] = mapped_column(Float, nullable=True)
    dxy_ret: Mapped[float] = mapped_column(Float, nullable=True)
    sox_close: Mapped[float] = mapped_column(Float, nullable=True)
    sox_ret: Mapped[float] = mapped_column(Float, nullable=True)
    us_idx_close: Mapped[float] = mapped_column(Float, nullable=True)  # S&P 500 (^GSPC)
    us_idx_ret: Mapped[float] = mapped_column(Float, nullable=True)
    vix_close: Mapped[float] = mapped_column(Float, nullable=True)
    vix_ret: Mapped[float] = mapped_column(Float, nullable=True)
    usd_twd_close: Mapped[float] = mapped_column(Float, nullable=True)
    usd_twd_ret: Mapped[float] = mapped_column(Float, nullable=True)
    # 證交所 30+ 類分類指數收盤點數與月報酬率 (%) — JSON map: {sector_code: value}
    sector_closes: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    sector_returns: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


class AssetPerformanceMonthly(Base):
    """輔助表：各基金／ETF 月頻淨值與月報酬率（供扣除價格漂移與步驟四賽跑圖使用）"""
    __tablename__ = "asset_performance_monthly"
    __table_args__ = (
        UniqueConstraint("asset_id", "month", name="uq_asset_perf_month"),
        Index("ix_apm_asset_month", "asset_id", "month"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    asset_id: Mapped[str] = mapped_column(String(32), ForeignKey("asset_master.asset_id", ondelete="CASCADE"), nullable=False)
    month: Mapped[str] = mapped_column(String(7), nullable=False)
    nav: Mapped[float] = mapped_column(Float, nullable=True)
    monthly_return_pct: Mapped[float] = mapped_column(Float, nullable=True)
    cum_index: Mapped[float] = mapped_column(Float, nullable=True)


class StockSectorMap(Base):
    """輔助表：上市(TWSE) + 上櫃(TPEx) 全台股股票代號 -> 標準產業分類代碼"""
    __tablename__ = "stock_sector_map"

    stock_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    stock_name: Mapped[str] = mapped_column(String(128), nullable=True)
    market: Mapped[str] = mapped_column(String(16), nullable=True)  # TWSE / TPEx / ETF
    industry_raw: Mapped[str] = mapped_column(String(64), nullable=True)
    sector_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    is_post2023_new_sector: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
