import { useEffect, useMemo, useRef, useState } from 'react';
import * as echarts from 'echarts';
import { Play, Pause, RotateCcw, Eye } from 'lucide-react';
import type { RegressionRunResponse, SectorRegressionResult } from '../types';

interface Props {
  result: RegressionRunResponse;
  activeSectorCode: string;
}

const FACTOR_COLORS = ['#38bdf8', '#f472b6', '#a78bfa', '#34d399', '#fb923c'];

export function Step4RaceChart({ result, activeSectorCode }: Props) {
  const chartContainerRef = useRef<HTMLDivElement | null>(null);
  const chartInstanceRef = useRef<echarts.ECharts | null>(null);

  const race = result.race_chart;
  const totalMonths = race.months.length;

  const activeSector: SectorRegressionResult =
    result.sector_results.find((s) => s.target_sector === activeSectorCode) ||
    result.sector_results[0];

  // Window selection state: startIndex (0-based) and obsLength
  const [startIdx, setStartIdx] = useState<number>(0);
  const [obsLength, setObsLength] = useState<number>(totalMonths);
  const [alignMode, setAlignMode] = useState<'START' | 'END'>('START');
  const [showSectorWeight, setShowSectorWeight] = useState<boolean>(true);

  // Playback cursor: how many months inside [startIdx .. endIdx] are currently revealed (1 .. actualWindowLen)
  const actualWindowLen = Math.max(2, Math.min(obsLength, totalMonths - startIdx));
  const endIdx = startIdx + actualWindowLen - 1;

  const [cursorStep, setCursorStep] = useState<number>(actualWindowLen);
  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  const [speedMs, setSpeedMs] = useState<number>(360);

  // Reset window cleanly when a new asset/timeline length arrives
  useEffect(() => {
    setStartIdx(0);
    setObsLength(totalMonths);
    setCursorStep(totalMonths);
    setIsPlaying(false);
  }, [race.asset_id, totalMonths]);

  // Clamp cursorStep whenever window changes
  useEffect(() => {
    setCursorStep((prev) => Math.min(Math.max(1, prev), actualWindowLen));
  }, [actualWindowLen]);

  // Animation interval timer
  useEffect(() => {
    if (!isPlaying) return;
    const timer = window.setInterval(() => {
      setCursorStep((prev) => {
        if (prev >= actualWindowLen) {
          setIsPlaying(false);
          return actualWindowLen;
        }
        return prev + 1;
      });
    }, speedMs);
    return () => window.clearInterval(timer);
  }, [isPlaying, actualWindowLen, speedMs]);

  const handleTogglePlay = () => {
    if (isPlaying) {
      setIsPlaying(false);
    } else {
      if (cursorStep >= actualWindowLen) {
        setCursorStep(1);
      }
      setIsPlaying(true);
    }
  };

  const handleResetFullWindow = () => {
    setIsPlaying(false);
    setStartIdx(0);
    setObsLength(totalMonths);
    setCursorStep(totalMonths);
  };

  // Map factor_code -> coefficient metadata for active sector
  const coeffMap = useMemo(() => {
    const m = new Map<string, { beta: number; std_beta: number; significant: boolean }>();
    if (activeSector) {
      for (const c of activeSector.coefficients) {
        m.set(c.factor_code, {
          beta: c.beta,
          std_beta: c.std_beta,
          significant: c.significant,
        });
      }
    }
    return m;
  }, [activeSector]);

  // Build ECharts option
  const chartOption = useMemo<echarts.EChartsOption>(() => {
    const windowMonths = race.months.slice(startIdx, endIdx + 1);
    const refIdx = alignMode === 'START' ? startIdx : endIdx;

    const normalizeSlice = (arr: (number | null)[]): (number | null)[] => {
      const denom = arr[refIdx];
      if (denom === null || denom === undefined || Math.abs(denom) < 1e-12) {
        return windowMonths.map(() => null);
      }
      return windowMonths.map((_, offset) => {
        if (offset >= cursorStep) return null; // Not yet revealed in race animation
        const v = arr[startIdx + offset];
        if (v === null || v === undefined) return null;
        return Number(((v / denom) * 100.0).toFixed(2));
      });
    };

    const seriesList: echarts.SeriesOption[] = [];

    // 1. Optional Target Sector Monthly Holding Weight W_{s,t} (%) on Right Y-Axis
    const secTimeline = activeSector
      ? race.sector_timelines[activeSector.target_sector]
      : undefined;
    const sectorSeriesName = secTimeline
      ? `${secTimeline.sector_name_zh} 持股權重 (%)`
      : '目標板塊持股權重 (%)';

    if (showSectorWeight && secTimeline) {
      const weightData = windowMonths.map((_, offset) => {
        if (offset >= cursorStep) return null;
        return secTimeline.weights_pct[startIdx + offset] ?? 0;
      });
      seriesList.push({
        name: sectorSeriesName,
        type: 'line',
        yAxisIndex: 1,
        step: 'middle',
        symbol: 'none',
        lineStyle: { width: 1.5, color: 'rgba(99, 102, 241, 0.55)', type: 'dotted' },
        areaStyle: {
          color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
            { offset: 0, color: 'rgba(99, 102, 241, 0.24)' },
            { offset: 1, color: 'rgba(99, 102, 241, 0.03)' },
          ]),
        },
        itemStyle: { color: '#818cf8' },
        data: weightData,
        z: 1,
      });
    }

    // 2. Main Fund Cumulative Return Curve (Thick glowing line)
    const mainFundName = `${race.asset_name_zh} (${race.asset_id}) [主檔]`;
    seriesList.push({
      name: mainFundName,
      type: 'line',
      yAxisIndex: 0,
      smooth: 0.2,
      showSymbol: false,
      lineStyle: {
        width: 4,
        color: '#fbbf24',
        shadowColor: 'rgba(251, 191, 36, 0.35)',
        shadowBlur: 10,
      },
      itemStyle: { color: '#fbbf24' },
      data: normalizeSlice(race.asset_index_values),
      z: 10,
    });

    // 3. Top 5 Influential Factors for Active Sector
    const top5Codes = activeSector?.top5_factors || [];
    top5Codes.forEach((fc, idx) => {
      const fSeries = race.factors[fc];
      if (!fSeries) return;
      const cMeta = coeffMap.get(fc);
      const isNeg = cMeta ? cMeta.beta < 0 : false;
      const labelSuffix = [
        fSeries.is_rate ? '同軸虛擬指數' : '',
        isNeg ? '負相關 β<0' : '正相關',
      ]
        .filter(Boolean)
        .join('・');
      const displayName = `${fSeries.name_zh} (${labelSuffix})`;
      const color = FACTOR_COLORS[idx % FACTOR_COLORS.length];

      seriesList.push({
        name: displayName,
        type: 'line',
        yAxisIndex: 0,
        smooth: 0.2,
        showSymbol: false,
        lineStyle: {
          width: 1.9,
          color,
          type: isNeg ? 'dashed' : 'solid',
        },
        itemStyle: { color },
        data: normalizeSlice(fSeries.index_values),
        z: 5,
      });
    });

    // Fixed Y-axis bounds across the ENTIRE selected window [startIdx .. endIdx]
    // so during animation playback the Y-axis never jumps!
    const allFullNormalizedVals: number[] = [];
    const collectFullWindowVals = (arr: (number | null)[]) => {
      const denom = arr[refIdx];
      if (!denom || Math.abs(denom) < 1e-12) return;
      for (let i = startIdx; i <= endIdx; i++) {
        const v = arr[i];
        if (v !== null && v !== undefined) {
          allFullNormalizedVals.push((v / denom) * 100.0);
        }
      }
    };
    collectFullWindowVals(race.asset_index_values);
    top5Codes.forEach((fc) => {
      const fSeries = race.factors[fc];
      if (fSeries) collectFullWindowVals(fSeries.index_values);
    });

    const minVal = allFullNormalizedVals.length ? Math.min(...allFullNormalizedVals) : 80;
    const maxVal = allFullNormalizedVals.length ? Math.max(...allFullNormalizedVals) : 120;
    const pad = Math.max(3, (maxVal - minVal) * 0.08);
    const yMin = Math.floor(minVal - pad);
    const yMax = Math.ceil(maxVal + pad);

    const maxSecW =
      secTimeline && secTimeline.weights_pct.length
        ? Math.max(20, Math.ceil(Math.max(...secTimeline.weights_pct.slice(startIdx, endIdx + 1)) * 1.25))
        : 100;

    return {
      backgroundColor: 'transparent',
      animationDuration: 220,
      animationEasing: 'cubicOut',
      tooltip: {
        trigger: 'axis',
        backgroundColor: 'rgba(15, 23, 42, 0.95)',
        borderColor: '#334155',
        textStyle: { color: '#f1f5f9', fontSize: 12 },
        formatter: (params: unknown) => {
          const items = Array.isArray(params) ? params : [];
          if (!items.length) return '';
          const dataIndex = items[0].dataIndex as number;
          const absIdx = startIdx + dataIndex;
          const monthLabel = race.months[absIdx] || '';
          const fundRet = race.asset_monthly_returns[absIdx];
          const adw = secTimeline?.active_delta_w[absIdx];

          let html = `<div style="font-weight:700;margin-bottom:6px;border-bottom:1px solid #334155;padding-bottom:4px;">📅 ${monthLabel}`;
          if (fundRet !== null && fundRet !== undefined) {
            html += ` <span style="color:#cbd5e1;font-weight:400;">(主檔單月 ${fundRet >= 0 ? '+' : ''}${fundRet.toFixed(2)}%)</span>`;
          }
          if (adw !== null && adw !== undefined && secTimeline) {
            html += `<br/><span style="font-size:11px;color:#a5b4fc;">${secTimeline.sector_name_zh} 當月近似主動加減碼：${adw >= 0 ? '+' : ''}${adw.toFixed(2)} pp</span>`;
          }
          html += `</div>`;

          for (const it of items) {
            if (it.value === null || it.value === undefined) continue;
            const isWeight = it.seriesName === sectorSeriesName;
            const unitSuffix = isWeight ? '% (占淨值權重)' : '% (基準=100%)';
            html += `<div style="display:flex;justify-content:space-between;gap:14px;margin:3px 0;">
              <span>${it.marker} ${it.seriesName}</span>
              <strong style="font-family:monospace;">${Number(it.value).toFixed(2)}${unitSuffix}</strong>
            </div>`;
          }

          // Also show raw rate levels for rate factors in Top 5
          for (const fc of top5Codes) {
            const fs = race.factors[fc];
            if (fs && fs.is_rate) {
              const lvl = fs.raw_levels[absIdx];
              const chg = fs.raw_changes[absIdx];
              if (lvl !== null && lvl !== undefined) {
                html += `<div style="font-size:11px;color:#94a3b8;margin-top:3px;">↳ ${fs.name_zh}原始值：${lvl.toFixed(2)}% (${chg && chg >= 0 ? '+' : ''}${chg ?? 0} bps)</div>`;
              }
            }
          }
          return html;
        },
      },
      legend: {
        top: 4,
        left: 8,
        right: 8,
        type: 'scroll',
        textStyle: { color: '#cbd5e1', fontSize: 11 },
        pageTextStyle: { color: '#94a3b8' },
        pageIconColor: '#818cf8',
        pageIconInactiveColor: '#475569',
      },
      grid: {
        top: 68,
        left: 58,
        right: showSectorWeight ? 62 : 24,
        bottom: 36,
      },
      xAxis: {
        type: 'category',
        data: windowMonths,
        boundaryGap: false,
        axisLine: { lineStyle: { color: '#475569' } },
        axisLabel: { color: '#94a3b8', fontSize: 11 },
      },
      yAxis: [
        {
          type: 'value',
          name: alignMode === 'START' ? '對齊起點 (100%)' : '對齊終點 (100%)',
          nameGap: 14,
          nameTextStyle: { color: '#94a3b8', fontSize: 11, align: 'left' },
          min: yMin,
          max: yMax,
          axisLabel: {
            color: '#cbd5e1',
            fontSize: 11,
            formatter: '{value}%',
          },
          splitLine: { lineStyle: { color: 'rgba(51, 65, 85, 0.45)' } },
        },
        {
          type: 'value',
          name: showSectorWeight ? '板塊權重(%)' : '',
          nameGap: 14,
          nameTextStyle: { color: '#818cf8', fontSize: 11, align: 'right' },
          min: 0,
          max: maxSecW,
          show: showSectorWeight,
          axisLabel: {
            color: '#818cf8',
            fontSize: 11,
            formatter: '{value}%',
          },
          splitLine: { show: false },
        },
      ],
      series: seriesList,
    };
  }, [
    race,
    activeSector,
    startIdx,
    endIdx,
    cursorStep,
    alignMode,
    showSectorWeight,
    coeffMap,
  ]);

  // Mount & ResizeObserver for ECharts
  useEffect(() => {
    if (!chartContainerRef.current) return;
    const inst = echarts.init(chartContainerRef.current);
    chartInstanceRef.current = inst;

    const ro = new ResizeObserver(() => {
      inst.resize();
    });
    ro.observe(chartContainerRef.current);

    return () => {
      ro.disconnect();
      inst.dispose();
      chartInstanceRef.current = null;
    };
  }, []);

  useEffect(() => {
    if (chartInstanceRef.current) {
      chartInstanceRef.current.setOption(chartOption, { notMerge: true });
    }
  }, [chartOption]);

  const currentDisplayMonth = race.months[startIdx + cursorStep - 1] || race.months[endIdx];

  return (
    <section className="rounded-2xl border border-slate-800 bg-slate-900/75 p-5 shadow-xl">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-indigo-500/20 text-xs font-bold text-indigo-300 ring-1 ring-indigo-500/40">
            4
          </span>
          <div>
            <h2 className="text-base font-semibold text-white sm:text-lg">
              步驟四：動態逐月賽跑折線圖（主檔 ×「{activeSector?.target_sector_name_zh}」影響力前五大因子）
            </h2>
            <p className="text-xs text-slate-400">
              主檔粗黃線高亮；負相關因子以虛線及圖例標註；利率因子已轉為同軸虛擬指數（+10 bps ≈ +1%）對齊 100%
            </p>
          </div>
        </div>

        {/* Start=100% vs End=100% Segmented Toggle */}
        <div className="inline-flex rounded-xl border border-slate-700 bg-slate-950 p-1">
          <button
            type="button"
            onClick={() => setAlignMode('START')}
            className={`cursor-pointer rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
              alignMode === 'START'
                ? 'bg-indigo-600 text-white shadow'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            對齊起點 (左側 = 100%)
          </button>
          <button
            type="button"
            onClick={() => setAlignMode('END')}
            className={`cursor-pointer rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
              alignMode === 'END'
                ? 'bg-indigo-600 text-white shadow'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            對齊終點 (右側 = 100%)
          </button>
        </div>
      </div>

      {/* Window Controls Bar */}
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800 bg-slate-950/60 px-4 py-3 text-xs">
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-1.5">
            <label htmlFor="race-start-month" className="text-slate-400">
              起始月：
            </label>
            <select
              id="race-start-month"
              name="race_start_month"
              value={startIdx}
              onChange={(e) => {
                setIsPlaying(false);
                const nextStart = Number(e.target.value);
                setStartIdx(nextStart);
                const maxRemain = totalMonths - nextStart;
                const nextLen = Math.min(obsLength, maxRemain);
                setCursorStep(Math.max(2, nextLen));
              }}
              className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1 text-xs text-slate-100 focus:border-indigo-500 focus:outline-none"
            >
              {race.months.slice(0, Math.max(1, totalMonths - 2)).map((m, idx) => (
                <option key={m} value={idx}>
                  第 {idx + 1} 月 ({m})
                </option>
              ))}
            </select>
          </div>

          <div className="flex items-center gap-1.5">
            <label htmlFor="race-obs-length" className="text-slate-400">
              往後觀察長度：
            </label>
            <input
              id="race-obs-length"
              name="race_obs_length"
              type="number"
              min={3}
              max={Math.max(3, totalMonths - startIdx)}
              value={actualWindowLen}
              onChange={(e) => {
                setIsPlaying(false);
                const val = Math.max(
                  3,
                  Math.min(Number(e.target.value) || 3, totalMonths - startIdx)
                );
                setObsLength(val);
                setCursorStep(val);
              }}
              className="w-16 rounded-lg border border-slate-700 bg-slate-900 px-2 py-1 text-center font-mono text-xs text-slate-100 focus:border-indigo-500 focus:outline-none"
            />
            <span className="text-slate-400">
              個月（終點：{race.months[endIdx]}）
            </span>
          </div>

          <button
            type="button"
            onClick={handleResetFullWindow}
            className="cursor-pointer rounded-lg border border-slate-700 bg-slate-800/80 px-2.5 py-1 text-xs text-slate-300 transition hover:bg-slate-700"
          >
            重設全區間 ({totalMonths} 月)
          </button>
        </div>

        <label className="flex cursor-pointer items-center gap-1.5 text-indigo-300">
          <input
            id="race-show-sector-weight"
            name="race_show_sector_weight"
            type="checkbox"
            checked={showSectorWeight}
            onChange={(e) => setShowSectorWeight(e.target.checked)}
            className="h-4 w-4 rounded border-slate-600 bg-slate-900 text-indigo-500"
          />
          <Eye className="h-3.5 w-3.5" />
          疊加「{activeSector?.target_sector_name_zh}」每月實際持股權重 (%)
        </label>
      </div>

      {/* ECharts Canvas */}
      <div
        ref={chartContainerRef}
        className="h-[450px] w-full rounded-xl border border-slate-800/80 bg-slate-950/50 p-2"
      />

      {/* Bottom Playback Timeline Scrubber */}
      <div className="mt-4 flex flex-wrap items-center gap-3 rounded-xl border border-slate-800 bg-slate-950/70 px-4 py-3">
        <button
          type="button"
          onClick={handleTogglePlay}
          className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-1.5 text-xs font-bold text-white shadow transition hover:bg-indigo-500"
        >
          {isPlaying ? (
            <>
              <Pause className="h-3.5 w-3.5 fill-current" />
              暫停動畫
            </>
          ) : (
            <>
              <Play className="h-3.5 w-3.5 fill-current" />
              播放逐月賽跑
            </>
          )}
        </button>

        <button
          type="button"
          onClick={() => {
            setIsPlaying(false);
            setCursorStep(1);
          }}
          title="回到視窗起點月"
          className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1.5 text-xs text-slate-300 transition hover:bg-slate-700"
        >
          <RotateCcw className="h-3.5 w-3.5" />
          起點
        </button>

        <div className="flex flex-1 items-center gap-3">
          <input
            id="race-timeline-scrubber"
            name="race_timeline_scrubber"
            aria-label="逐月賽跑時間軸進度"
            type="range"
            min={1}
            max={actualWindowLen}
            value={cursorStep}
            onChange={(e) => {
              setIsPlaying(false);
              setCursorStep(Number(e.target.value));
            }}
            className="h-2 flex-1 cursor-pointer accent-indigo-500"
          />
          <span className="min-w-[145px] text-right font-mono text-xs text-slate-300">
            進度：<strong className="text-amber-300">{currentDisplayMonth}</strong> ({cursorStep}/
            {actualWindowLen} 月)
          </span>
        </div>

        <select
          id="race-playback-speed"
          name="race_playback_speed"
          aria-label="動畫播放速度"
          value={speedMs}
          onChange={(e) => setSpeedMs(Number(e.target.value))}
          className="rounded-lg border border-slate-700 bg-slate-900 px-2 py-1 text-xs text-slate-300"
        >
          <option value={500}>慢速 0.7x</option>
          <option value={360}>標準 1.0x</option>
          <option value={180}>快速 2.0x</option>
        </select>
      </div>
    </section>
  );
}
