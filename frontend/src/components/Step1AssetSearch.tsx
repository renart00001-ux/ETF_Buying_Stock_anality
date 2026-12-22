import React, { useState } from 'react';
import { Search, Loader2, CheckCircle2, XCircle, Layers, Building2 } from 'lucide-react';
import type { AssetDetailResponse, AssetSearchItem } from '../types';

interface Props {
  assetDetail: AssetDetailResponse | null;
  loading: boolean;
  errorMsg: string | null;
  onSearch: (q: string) => void;
}

const QUICK_BENCHMARKS = [
  { code: 'ACCY14', label: '國泰小龍 (ACCY14)' },
  { code: '0050', label: '元大台灣50 (0050)' },
  { code: '0056', label: '元大高股息 (0056)' },
  { code: '00878', label: '國泰永續高股息 (00878)' },
  { code: '00919', label: '群益台灣精選高息 (00919)' },
  { code: '00929', label: '復華台灣科技優息 (00929)' },
];

export function Step1AssetSearch({ assetDetail, loading, errorMsg, onSearch }: Props) {
  const [inputVal, setInputVal] = useState('ACCY14');

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (inputVal.trim()) {
      onSearch(inputVal.trim());
    }
  };

  const handleQuickPick = (itemCode: string) => {
    setInputVal(itemCode);
    onSearch(itemCode);
  };

  const handleSelectCandidate = (cand: AssetSearchItem) => {
    setInputVal(cand.asset_id);
    onSearch(cand.asset_id);
  };

  const asset = assetDetail?.asset;

  return (
    <section className="rounded-2xl border border-slate-800 bg-slate-900/75 p-5 shadow-xl">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-indigo-500/20 text-xs font-bold text-indigo-300 ring-1 ring-indigo-500/40">
            1
          </span>
          <h2 className="text-base font-semibold text-white sm:text-lg">
            步驟一：搜尋目標台股基金／ETF
          </h2>
        </div>
        <span className="text-xs text-slate-400">
          支援全 SITCA 境內台股主動型股票基金 (AA1) ＋ 台股原型 ETF (AH11)
        </span>
      </div>

      <form onSubmit={handleSubmit} className="flex flex-col gap-2.5 sm:flex-row">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute top-1/2 left-3.5 h-4 w-4 -translate-y-1/2 text-slate-400" />
          <input
            id="asset-search-input"
            name="asset_query"
            aria-label="輸入基金或 ETF 中文名稱或代碼"
            type="text"
            value={inputVal}
            onChange={(e) => setInputVal(e.target.value)}
            placeholder="輸入基金/ETF 中文名稱或代碼（例：國泰小龍、ACCY14、0050、00878）"
            className="w-full rounded-xl border border-slate-700 bg-slate-950/90 py-2.5 pr-4 pl-10 text-sm text-slate-100 placeholder-slate-500 transition focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/30 focus:outline-none"
          />
        </div>
        <button
          type="submit"
          disabled={loading || !inputVal.trim()}
          className="inline-flex cursor-pointer items-center justify-center gap-2 rounded-xl bg-indigo-600 px-5 py-2.5 text-sm font-semibold text-white shadow-md transition hover:bg-indigo-500 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {loading ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" />
              檢索載入中...
            </>
          ) : (
            <>
              <Search className="h-4 w-4" />
              搜尋載入標的
            </>
          )}
        </button>
      </form>

      {/* Quick Benchmark Chips */}
      <div className="mt-3 flex flex-wrap items-center gap-1.5">
        <span className="mr-1 text-xs text-slate-400">熱門範例：</span>
        {QUICK_BENCHMARKS.map((b) => (
          <button
            key={b.code}
            type="button"
            onClick={() => handleQuickPick(b.code)}
            disabled={loading}
            className={`cursor-pointer rounded-lg border px-2.5 py-1 text-xs transition ${
              asset?.asset_id === b.code
                ? 'border-indigo-500/70 bg-indigo-500/20 font-medium text-indigo-200'
                : 'border-slate-700/80 bg-slate-800/60 text-slate-300 hover:border-slate-600 hover:bg-slate-800'
            }`}
          >
            {b.label}
          </button>
        ))}
      </div>

      {/* Error State (locks subsequent steps) */}
      {errorMsg && (
        <div className="mt-4 flex items-center gap-2.5 rounded-xl border border-rose-500/50 bg-rose-950/50 px-4 py-3 text-sm text-rose-200">
          <XCircle className="h-5 w-5 shrink-0 text-rose-400" />
          <div>
            <p className="font-semibold text-rose-300">{errorMsg}</p>
            <p className="mt-0.5 text-xs text-rose-300/80">
              後續因子選擇與迴歸分析步驟已鎖定，請重新輸入有效的台股主動型股票基金或台股原型 ETF。
            </p>
          </div>
        </div>
      )}

      {/* Loaded Asset Summary Card */}
      {!errorMsg && asset && (
        <div className="mt-4 rounded-xl border border-emerald-500/30 bg-emerald-950/20 p-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <CheckCircle2 className="h-5 w-5 shrink-0 text-emerald-400" />
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-base font-bold text-white">{asset.name_zh}</span>
                  <span className="rounded-md bg-slate-800 px-2 py-0.5 font-mono text-xs font-semibold text-indigo-300 ring-1 ring-slate-700">
                    {asset.asset_id}
                  </span>
                  <span
                    className={`rounded-md px-2 py-0.5 text-xs font-medium ${
                      asset.asset_type === 'ETF'
                        ? 'bg-sky-500/20 text-sky-300'
                        : 'bg-violet-500/20 text-violet-300'
                    }`}
                  >
                    {asset.asset_type === 'ETF' ? '台股原型 ETF' : '境內主動股票基金'}
                  </span>
                </div>
                <p className="mt-1 text-xs text-emerald-300/90">
                  已載入 <strong>{asset.total_months}</strong> 個月原始前十大持股（迴歸有效差分樣本{' '}
                  <strong>{asset.effective_regression_months}</strong> 個月：
                  {assetDetail.period_start} ～ {assetDetail.period_end}）
                  {asset.effective_regression_months < 60 && (
                    <span className="ml-2 rounded bg-amber-500/20 px-1.5 py-0.5 text-amber-300">
                      註：此標的成立未滿 60 個月，已抓取全數實際歷史月份
                    </span>
                  )}
                </p>
              </div>
            </div>
          </div>

          {/* Core Sector Exposure Summary */}
          {assetDetail.core_sectors.length > 0 && (
            <div className="mt-3 border-t border-slate-800/80 pt-3">
              <div className="mb-1.5 flex items-center gap-1.5 text-xs text-slate-400">
                <Layers className="h-3.5 w-3.5 text-indigo-400" />
                <span>前十大持股聚合之核心暴露板塊（近 {asset.total_months} 月平均權重）：</span>
              </div>
              <div className="flex flex-wrap gap-2">
                {assetDetail.core_sectors.map((cs) => (
                  <div
                    key={cs.sector_code}
                    className="flex items-center gap-1.5 rounded-lg border border-slate-700/70 bg-slate-900/80 px-2.5 py-1 text-xs"
                  >
                    <span className="font-medium text-slate-200">{cs.sector_name_zh}</span>
                    <span className="font-mono font-semibold text-indigo-300">
                      均 {cs.avg_weight.toFixed(1)}%
                    </span>
                    <span className="text-slate-500">
                      (最新 {cs.latest_weight.toFixed(1)}%)
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Multiple Fuzzy Candidates Picker */}
          {assetDetail.candidates.length > 1 && (
            <div className="mt-3 border-t border-slate-800/80 pt-2.5">
              <div className="mb-1.5 flex items-center gap-1 text-xs text-slate-400">
                <Building2 className="h-3.5 w-3.5" />
                <span>同關鍵字其他相符標的（點擊可快速切換）：</span>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {assetDetail.candidates.map((cand) => (
                  <button
                    key={cand.asset_id}
                    type="button"
                    onClick={() => handleSelectCandidate(cand)}
                    className={`cursor-pointer rounded-md px-2 py-1 text-xs transition ${
                      cand.asset_id === asset.asset_id
                        ? 'bg-emerald-500/25 font-semibold text-emerald-200 ring-1 ring-emerald-500/50'
                        : 'bg-slate-800/80 text-slate-300 hover:bg-slate-700'
                    }`}
                  >
                    {cand.short_name_zh || cand.name_zh} ({cand.asset_id})
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
