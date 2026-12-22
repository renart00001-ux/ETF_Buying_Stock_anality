import { useState } from 'react';
import {
  SlidersHorizontal,
  ChevronDown,
  ChevronUp,
  RotateCcw,
  Play,
  Loader2,
  Lock,
  Sparkles,
} from 'lucide-react';
import type { AssetDetailResponse, FactorCatalogItem } from '../types';

interface Props {
  locked: boolean;
  catalog: FactorCatalogItem[];
  assetDetail: AssetDetailResponse | null;
  selectedFactors: string[];
  includeNonCore: boolean;
  running: boolean;
  onChangeFactors: (next: string[]) => void;
  onChangeIncludeNonCore: (val: boolean) => void;
  onResetDefaults: () => void;
  onSubmit: () => void;
}

export function Step2FactorSelector({
  locked,
  catalog,
  assetDetail,
  selectedFactors,
  includeNonCore,
  running,
  onChangeFactors,
  onChangeIncludeNonCore,
  onResetDefaults,
  onSubmit,
}: Props) {
  const [expandedMore, setExpandedMore] = useState(false);

  const defaultSet = new Set(assetDetail?.default_selected_factors || []);
  const selectedSet = new Set(selectedFactors);
  const atMax = selectedFactors.length >= 10;

  const toggleFactor = (code: string) => {
    if (locked) return;
    if (selectedSet.has(code)) {
      onChangeFactors(selectedFactors.filter((c) => c !== code));
    } else {
      if (atMax) return;
      onChangeFactors([...selectedFactors, code]);
    }
  };

  // Partition factors into Primary (recommended presets + key macro/global) vs Collapsible Pool
  const primaryCodes = new Set<string>([
    ...(assetDetail?.default_selected_factors || []),
    'TW10Y_BPS',
    'TAIEX_RET',
    'SOX_RET',
    'US_IDX_RET',
    'DXY_RET',
    'USD_TWD_RET',
  ]);

  const primaryFactors = catalog.filter((f) => primaryCodes.has(f.code));
  const extraMacroFactors = catalog.filter(
    (f) => !primaryCodes.has(f.code) && f.category !== 'TW_SECTOR'
  );
  const extraSectorFactors = catalog.filter(
    (f) => !primaryCodes.has(f.code) && f.category === 'TW_SECTOR'
  );

  const renderFactorCheckbox = (f: FactorCatalogItem) => {
    const checked = selectedSet.has(f.code);
    const isPreset = defaultSet.has(f.code);
    const disabled = locked || (!checked && atMax);

    return (
      <label
        key={f.code}
        title={f.description}
        className={`flex cursor-pointer items-start gap-2.5 rounded-xl border p-2.5 text-xs transition ${
          checked
            ? 'border-indigo-500/70 bg-indigo-500/15 text-white shadow-sm'
            : disabled
            ? 'cursor-not-allowed border-slate-800 bg-slate-950/40 text-slate-600'
            : 'border-slate-800 bg-slate-950/60 text-slate-300 hover:border-slate-700 hover:bg-slate-900'
        }`}
      >
        <input
          type="checkbox"
          name={`factor_${f.code}`}
          checked={checked}
          disabled={disabled}
          onChange={() => toggleFactor(f.code)}
          className="mt-0.5 h-4 w-4 rounded border-slate-600 bg-slate-900 text-indigo-500 focus:ring-indigo-500"
        />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="font-medium">{f.name_zh}</span>
            <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] text-slate-400">
              {f.unit}
            </span>
            {isPreset && (
              <span className="rounded bg-indigo-500/25 px-1.5 py-0.5 text-[10px] font-semibold text-indigo-300">
                預設核心
              </span>
            )}
            {!f.is_available_60m && (
              <span className="rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] text-amber-300">
                2023/07新編・未滿60月
              </span>
            )}
          </div>
        </div>
      </label>
    );
  };

  return (
    <section
      className={`rounded-2xl border border-slate-800 bg-slate-900/75 p-5 shadow-xl transition ${
        locked ? 'pointer-events-none opacity-45 select-none' : ''
      }`}
    >
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-indigo-500/20 text-xs font-bold text-indigo-300 ring-1 ring-indigo-500/40">
            2
          </span>
          <h2 className="text-base font-semibold text-white sm:text-lg">
            步驟二：自選前月解釋因子池（Lag-1 自變數，上限 10 項）
          </h2>
          {locked && <Lock className="h-4 w-4 text-rose-400" />}
        </div>

        <div className="flex items-center gap-3">
          <span
            className={`rounded-lg px-2.5 py-1 text-xs font-semibold ${
              selectedFactors.length === 0
                ? 'bg-rose-500/20 text-rose-300'
                : atMax
                ? 'bg-amber-500/20 text-amber-300'
                : 'bg-indigo-500/20 text-indigo-300'
            }`}
          >
            已選 {selectedFactors.length} / 10 個因子
          </span>
          <button
            type="button"
            onClick={onResetDefaults}
            disabled={locked}
            className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-slate-700 bg-slate-800/80 px-2.5 py-1 text-xs text-slate-300 transition hover:bg-slate-700"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            重設為標的推薦預設
          </button>
        </div>
      </div>

      {/* Primary Recommended & Core Macro Factors */}
      <div className="mb-2 flex items-center gap-1.5 text-xs font-medium text-indigo-300">
        <Sparkles className="h-3.5 w-3.5" />
        <span>依「{assetDetail?.asset.name_zh || '目標基金'}」自動連動之核心類股與主要總經因子：</span>
      </div>
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
        {primaryFactors.map(renderFactorCheckbox)}
      </div>

      {/* Collapsible Additional TWSE 30+ Sectors & Backup Indicators */}
      <div className="mt-4 rounded-xl border border-slate-800 bg-slate-950/50">
        <button
          type="button"
          onClick={() => setExpandedMore((v) => !v)}
          className="flex w-full cursor-pointer items-center justify-between px-4 py-2.5 text-left text-xs font-medium text-slate-300 transition hover:text-white"
        >
          <span className="flex items-center gap-2">
            <SlidersHorizontal className="h-3.5 w-3.5 text-slate-400" />
            展開更多證交所 30+ 分類指數與備選指標（臺銀一年期定存利率、VIX 恐慌指數等共{' '}
            {extraMacroFactors.length + extraSectorFactors.length} 項）
          </span>
          {expandedMore ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
        </button>

        {expandedMore && (
          <div className="space-y-4 border-t border-slate-800 p-4">
            {extraMacroFactors.length > 0 && (
              <div>
                <p className="mb-2 text-xs font-semibold text-slate-400">
                  備選利率與波動率指標：
                </p>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
                  {extraMacroFactors.map(renderFactorCheckbox)}
                </div>
              </div>
            )}
            <div>
              <p className="mb-2 text-xs font-semibold text-slate-400">
                證交所其餘產業分類指數（月報酬率 %）：
              </p>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
                {extraSectorFactors.map(renderFactorCheckbox)}
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Footer Submit Bar */}
      <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-slate-800 pt-4">
        <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-300">
          <input
            id="include-non-core"
            name="include_non_core"
            type="checkbox"
            checked={includeNonCore}
            onChange={(e) => onChangeIncludeNonCore(e.target.checked)}
            className="h-4 w-4 rounded border-slate-600 bg-slate-900 text-indigo-500"
          />
          同時計算「其他／非核心類股彙總」迴歸頁籤
        </label>

        <button
          type="button"
          onClick={onSubmit}
          disabled={locked || running || selectedFactors.length < 1 || selectedFactors.length > 10}
          className="inline-flex cursor-pointer items-center gap-2 rounded-xl bg-emerald-600 px-6 py-2.5 text-sm font-bold text-white shadow-lg shadow-emerald-950/50 transition hover:bg-emerald-500 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {running ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" />
              OLS (HAC) 迴歸運算中...
            </>
          ) : (
            <>
              <Play className="h-4 w-4 fill-current" />
              Submit 執行核心板塊歸因迴歸
            </>
          )}
        </button>
      </div>
    </section>
  );
}
