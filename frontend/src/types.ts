export interface PresetFactorItem {
  rank: number;
  factor_code: string;
  name_zh: string;
  avg_exposure_weight: number;
  is_core_sector: boolean;
}

export interface CoreSectorSummary {
  sector_code: string;
  sector_name_zh: string;
  avg_weight: number;
  latest_weight: number;
  max_weight: number;
}

export interface AssetSearchItem {
  asset_id: string;
  asset_type: 'FUND' | 'ETF' | string;
  name_zh: string;
  short_name_zh?: string | null;
  company_name?: string | null;
  ticker?: string | null;
  moneydj_id?: string | null;
  last_fetched_month?: string | null;
  total_months: number;
  effective_regression_months: number;
}

export interface AssetDetailResponse {
  asset: AssetSearchItem;
  candidates: AssetSearchItem[];
  core_sectors: CoreSectorSummary[];
  default_selected_factors: string[];
  preset_factors: PresetFactorItem[];
  period_start?: string | null;
  period_end?: string | null;
}

export interface FactorCatalogItem {
  code: string;
  name_zh: string;
  category: 'MACRO_RATE' | 'GLOBAL_MKT' | 'TW_SECTOR' | string;
  unit: string;
  is_rate: boolean;
  is_available_60m: boolean;
  description: string;
}

export interface FactorCoefficientResult {
  factor_code: string;
  factor_name_zh: string;
  unit: string;
  beta: number;
  std_beta: number;
  std_err: number;
  t_stat: number;
  p_value: number;
  significant: boolean;
  direction: 'POSITIVE' | 'NEGATIVE';
  vif: number;
  vif_warning: boolean;
  influence_rank: number;
}

export interface SectorRegressionResult {
  target_sector: string;
  target_sector_name_zh: string;
  avg_weight_pct: number;
  latest_weight_pct: number;
  sample_size: number;
  period_start: string;
  period_end: string;
  r2: number;
  adj_r2: number;
  f_pvalue?: number | null;
  intercept: number;
  has_vif_warning: boolean;
  coefficients: FactorCoefficientResult[];
  top5_factors: string[];
}

export interface RaceFactorSeries {
  factor_code: string;
  name_zh: string;
  unit: string;
  is_rate: boolean;
  index_values: (number | null)[];
  raw_changes: (number | null)[];
  raw_levels: (number | null)[];
}

export interface SectorWeightTimeline {
  sector_code: string;
  sector_name_zh: string;
  weights_pct: number[];
  active_delta_w: (number | null)[];
  raw_delta_w: (number | null)[];
}

export interface RaceChartPayload {
  months: string[];
  asset_id: string;
  asset_name_zh: string;
  asset_index_values: number[];
  asset_monthly_returns: (number | null)[];
  factors: Record<string, RaceFactorSeries>;
  sector_timelines: Record<string, SectorWeightTimeline>;
}

export interface RegressionRunResponse {
  asset_id: string;
  asset_name_zh: string;
  asset_type: string;
  regression_mode: string;
  hac_maxlags: number;
  sector_results: SectorRegressionResult[];
  race_chart: RaceChartPayload;
}
