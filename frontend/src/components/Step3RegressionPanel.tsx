import { AlertCircle, CheckCircle, Sparkles, Trash2, TrendingUp, TrendingDown } from 'lucide-react';
import type { RegressionRunResponse, SectorRegressionResult } from '../types';

interface Props {
  result: RegressionRunResponse;
  activeSectorCode: string;
  onSelectSector: (sectorCode: string) => void;
  onRemoveFactorAndRerun?: (factorCodeToRemove: string) => void;
  canRemoveFactor: boolean;
}

export function Step3RegressionPanel({
  result,
  activeSectorCode,
  onSelectSector,
  onRemoveFactorAndRerun,
  canRemoveFactor,
}: Props) {
  const activeSector: SectorRegressionResult =
    result.sector_results.find((s) => s.target_sector === activeSectorCode) ||
    result.sector_results[0];

  if (!activeSector) return null;

  const maxAbsStdBeta = Math.max(
    0.01,
    ...activeSector.coefficients.map((c) => Math.abs(c.std_beta))
  );

  const highestVifFactor = [...activeSector.coefficients]
    .filter((c) => c.vif_warning)
    .sort((a, b) => b.vif - a.vif)[0];

  return (
    <section className="rounded-2xl border border-slate-800 bg-slate-900/75 p-5 shadow-xl">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-indigo-500/20 text-xs font-bold text-indigo-300 ring-1 ring-indigo-500/40">
            3
          </span>
          <div>
            <h2 className="text-base font-semibold text-white sm:text-lg">
              步驟三：核心板塊 OLS 迴歸結果與共線性體檢
            </h2>
            <p className="text-xs text-slate-400">
              應變數 Y：扣除當月漲跌漂移後之近似主動加減碼 ΔW_active (百分點 pp) ｜ 自變數 X：前一個月 (Lag-1) 因子 ｜ 標準誤：Newey-West HAC (maxlags={result.hac_maxlags})
            </p>
          </div>
        </div>
      </div>

      {/* Sector Tabs */}
      <div className="mb-4 flex flex-wrap gap-2 border-b border-slate-800 pb-3">
        {result.sector_results.map((sec) => {
          const isActive = sec.target_sector === activeSector.target_sector;
          const sigCount = sec.coefficients.filter((c) => c.significant).length;
          return (
            <button
              key={sec.target_sector}
              type="button"
              onClick={() => onSelectSector(sec.target_sector)}
              className={`cursor-pointer rounded-xl border px-3.5 py-2 text-left transition ${
                isActive
                  ? 'border-indigo-500 bg-indigo-500/20 text-white shadow-md'
                  : 'border-slate-800 bg-slate-950/60 text-slate-300 hover:border-slate-700 hover:bg-slate-900'
              }`}
            >
              <div className="flex items-center gap-2">
                <span className="text-xs font-bold sm:text-sm">
                  {sec.target_sector_name_zh}
                </span>
                {sec.has_vif_warning && (
                  <span
                    title="存在 VIF > 5 共線性警告"
                    className="h-2 w-2 rounded-full bg-amber-400"
                  />
                )}
              </div>
              <div className="mt-1 flex items-center gap-2 text-[11px] text-slate-400">
                <span>均權 {sec.avg_weight_pct.toFixed(1)}%</span>
                <span>•</span>
                <span className={sec.adj_r2 > 0.1 ? 'font-semibold text-emerald-300' : ''}>
                  Adj.R² {(sec.adj_r2 * 100).toFixed(1)}%
                </span>
                {sigCount > 0 && (
                  <span className="rounded bg-emerald-500/20 px-1.5 py-0.2 text-[10px] font-semibold text-emerald-300">
                    {sigCount} 顯著
                  </span>
                )}
              </div>
            </button>
          );
        })}
      </div>

      {/* Summary KPI Strip for Selected Sector */}
      <div className="mb-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-3">
          <p className="text-xs text-slate-400">當前分析板塊</p>
          <p className="mt-1 text-sm font-bold text-white sm:text-base">
            {activeSector.target_sector_name_zh}
          </p>
          <p className="mt-0.5 text-[11px] text-slate-400">
            平均權重 {activeSector.avg_weight_pct.toFixed(2)}% / 最新 {activeSector.latest_weight_pct.toFixed(2)}%
          </p>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-3">
          <p className="text-xs text-slate-400">解釋力 Adjusted R²</p>
          <p className="mt-1 font-mono text-base font-bold text-indigo-300 sm:text-lg">
            {(activeSector.adj_r2 * 100).toFixed(2)}%
          </p>
          <p className="mt-0.5 text-[11px] text-slate-500">
            原始 R²: {(activeSector.r2 * 100).toFixed(2)}%
          </p>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-3">
          <p className="text-xs text-slate-400">有效迴歸樣本數 (N)</p>
          <p className="mt-1 font-mono text-base font-bold text-white sm:text-lg">
            {activeSector.sample_size} 個月
          </p>
          <p className="mt-0.5 text-[11px] text-slate-500">
            {activeSector.period_start} ～ {activeSector.period_end}
          </p>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-3">
          <p className="text-xs text-slate-400">多重共線性體檢 (VIF)</p>
          {activeSector.has_vif_warning ? (
            <div className="mt-1 flex items-center gap-1.5 text-amber-300">
              <AlertCircle className="h-4 w-4 shrink-0 text-amber-400" />
              <span className="text-sm font-bold">亮黃燈 (VIF &gt; 5)</span>
            </div>
          ) : (
            <div className="mt-1 flex items-center gap-1.5 text-emerald-300">
              <CheckCircle className="h-4 w-4 shrink-0 text-emerald-400" />
              <span className="text-sm font-bold">健康 (全數 ≤ 5)</span>
            </div>
          )}
          <p className="mt-0.5 text-[11px] text-slate-500">
            含常數項中心化 VIF 檢定
          </p>
        </div>
      </div>

      {/* VIF Warning Callout with One-Click Remediation */}
      {activeSector.has_vif_warning && (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-500/40 bg-amber-950/40 px-4 py-3 text-xs text-amber-200">
          <div className="flex items-start gap-2.5">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
            <div>
              <p className="font-semibold text-amber-300">
                偵測到自變數高度共線性（VIF &gt; 5.0）
              </p>
              <p className="mt-0.5 text-amber-200/85">
                當大盤與高權重電子類股或美股指數同時納入時，共線性可能膨脹標準誤或導致係數正負號翻轉。建議剔除重複性最高的因子後重新運算。
              </p>
            </div>
          </div>

          {highestVifFactor && canRemoveFactor && onRemoveFactorAndRerun && (
            <button
              type="button"
              onClick={() => onRemoveFactorAndRerun(highestVifFactor.factor_code)}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-amber-500/25 px-3 py-1.5 text-xs font-semibold text-amber-200 ring-1 ring-amber-400/50 transition hover:bg-amber-500/35"
            >
              <Trash2 className="h-3.5 w-3.5" />
              剔除最高 VIF「{highestVifFactor.factor_name_zh} ({highestVifFactor.vif.toFixed(1)})」並重算
            </button>
          )}
        </div>
      )}

      {/* Regression Coefficients Table */}
      <div className="overflow-x-auto rounded-xl border border-slate-800">
        <table className="w-full border-collapse text-left text-xs sm:text-sm">
          <thead>
            <tr className="border-b border-slate-800 bg-slate-950/80 text-xs text-slate-400">
              <th className="px-3 py-2.5 font-semibold">影響力排序</th>
              <th className="px-3 py-2.5 font-semibold">前月解釋因子 (Lag-1)</th>
              <th className="px-3 py-2.5 text-right font-semibold">原始係數 β</th>
              <th className="px-3 py-2.5 font-semibold">標準化影響力 (Std. β)</th>
              <th className="px-3 py-2.5 text-right font-semibold">HAC t 值</th>
              <th className="px-3 py-2.5 text-right font-semibold">p-value (顯著性)</th>
              <th className="px-3 py-2.5 text-right font-semibold">VIF 體檢</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/70 bg-slate-900/40">
            {activeSector.coefficients.map((c) => {
              const barPct = Math.min(100, (Math.abs(c.std_beta) / maxAbsStdBeta) * 100);
              const isPos = c.beta >= 0;
              const inTop5 = c.influence_rank <= 5;
              return (
                <tr
                  key={c.factor_code}
                  className={`transition hover:bg-slate-800/40 ${
                    c.significant ? 'bg-emerald-950/15' : ''
                  }`}
                >
                  <td className="px-3 py-2.5 font-mono">
                    <div className="flex items-center gap-1.5">
                      <span
                        className={`inline-flex h-5 w-5 items-center justify-center rounded-full text-[11px] font-bold ${
                          inTop5
                            ? 'bg-indigo-500/25 text-indigo-300 ring-1 ring-indigo-500/40'
                            : 'bg-slate-800 text-slate-400'
                        }`}
                      >
                        {c.influence_rank}
                      </span>
                      {inTop5 && (
                        <span className="rounded bg-indigo-500/15 px-1.5 py-0.5 text-[10px] text-indigo-300">
                          賽跑圖 Top5
                        </span>
                      )}
                    </div>
                  </td>

                  <td className="px-3 py-2.5">
                    <div className="font-medium text-slate-100">{c.factor_name_zh}</div>
                    <div className="text-[11px] text-slate-500">
                      單位：{c.unit} ｜{' '}
                      {isPos
                        ? '正相關（前月漲 → 次月傾向加碼）'
                        : '負相關（前月跌 → 次月傾向左側加碼 / 漲則減碼）'}
                    </div>
                  </td>

                  <td className="px-3 py-2.5 text-right font-mono">
                    <span
                      className={`inline-flex items-center gap-1 font-semibold ${
                        isPos ? 'text-sky-300' : 'text-rose-300'
                      }`}
                    >
                      {isPos ? (
                        <TrendingUp className="h-3.5 w-3.5" />
                      ) : (
                        <TrendingDown className="h-3.5 w-3.5" />
                      )}
                      {isPos ? '+' : ''}
                      {c.beta.toFixed(4)}
                    </span>
                    <div className="text-[10px] text-slate-500">pp / {c.unit}</div>
                  </td>

                  <td className="px-3 py-2.5">
                    <div className="flex items-center gap-2">
                      <span
                        className={`w-14 text-right font-mono text-xs font-semibold ${
                          isPos ? 'text-sky-300' : 'text-rose-300'
                        }`}
                      >
                        {isPos ? '+' : ''}
                        {c.std_beta.toFixed(3)}
                      </span>
                      <div className="h-2 w-24 overflow-hidden rounded-full bg-slate-800">
                        <div
                          style={{ width: `${barPct}%` }}
                          className={`h-full rounded-full ${
                            isPos ? 'bg-sky-400' : 'bg-rose-400'
                          }`}
                        />
                      </div>
                    </div>
                  </td>

                  <td className="px-3 py-2.5 text-right font-mono text-slate-300">
                    {c.t_stat.toFixed(2)}
                  </td>

                  <td className="px-3 py-2.5 text-right font-mono">
                    {c.significant ? (
                      <span className="inline-flex items-center gap-1 rounded-md bg-emerald-500/20 px-2 py-0.5 text-xs font-bold text-emerald-300 ring-1 ring-emerald-500/40">
                        <Sparkles className="h-3 w-3" />
                        {c.p_value.toFixed(4)} (p&lt;0.05)
                      </span>
                    ) : (
                      <span className="text-slate-400">{c.p_value.toFixed(4)}</span>
                    )}
                  </td>

                  <td className="px-3 py-2.5 text-right font-mono">
                    {c.vif_warning ? (
                      <span className="inline-flex items-center gap-1 rounded-md bg-amber-500/20 px-2 py-0.5 text-xs font-bold text-amber-300 ring-1 ring-amber-500/40">
                        ⚠ {c.vif.toFixed(2)}
                      </span>
                    ) : (
                      <span className="text-slate-300">{c.vif.toFixed(2)}</span>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
