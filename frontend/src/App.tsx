import { useCallback, useEffect, useState } from 'react';
import { BarChart3, Server } from 'lucide-react';
import {
  ApiError,
  fetchFactorCatalog,
  fetchHealth,
  runRegression,
  searchAsset,
} from './api';
import type {
  AssetDetailResponse,
  FactorCatalogItem,
  RegressionRunResponse,
} from './types';
import { DisclaimerBanner } from './components/DisclaimerBanner';
import { Step1AssetSearch } from './components/Step1AssetSearch';
import { Step2FactorSelector } from './components/Step2FactorSelector';
import { Step3RegressionPanel } from './components/Step3RegressionPanel';
import { Step4RaceChart } from './components/Step4RaceChart';

export default function App() {
  const [healthInfo, setHealthInfo] = useState<{
    seeded_assets: number;
    latest_macro_month: string | null;
  } | null>(null);
  const [catalog, setCatalog] = useState<FactorCatalogItem[]>([]);

  // Step 1 state
  const [assetDetail, setAssetDetail] = useState<AssetDetailResponse | null>(null);
  const [searchLoading, setSearchLoading] = useState<boolean>(false);
  const [searchError, setSearchError] = useState<string | null>(null);

  // Step 2 state
  const [selectedFactors, setSelectedFactors] = useState<string[]>([]);
  const [includeNonCore, setIncludeNonCore] = useState<boolean>(true);

  // Step 3 & 4 state
  const [regLoading, setRegLoading] = useState<boolean>(false);
  const [regError, setRegError] = useState<string | null>(null);
  const [regResult, setRegResult] = useState<RegressionRunResponse | null>(null);
  const [activeSectorCode, setActiveSectorCode] = useState<string>('');

  const executeRegression = useCallback(
    async (assetId: string, factorsToRun: string[], incNonCore: boolean) => {
      if (!assetId || factorsToRun.length === 0) return;
      setRegLoading(true);
      setRegError(null);
      try {
        const res = await runRegression({
          asset_id: assetId,
          target_sector: 'ALL_TOP',
          factors: factorsToRun,
          include_non_core: incNonCore,
        });
        setRegResult(res);
        if (res.sector_results.length > 0) {
          setActiveSectorCode((prev) =>
            res.sector_results.some((s) => s.target_sector === prev)
              ? prev
              : res.sector_results[0].target_sector
          );
        }
      } catch (err) {
        const msg = err instanceof ApiError ? err.message : '執行迴歸運算時發生連線錯誤';
        setRegError(msg);
      } finally {
        setRegLoading(false);
      }
    },
    []
  );

  const handleSearch = useCallback(
    async (query: string, autoRun = true) => {
      setSearchLoading(true);
      setSearchError(null);
      setRegError(null);
      try {
        const detail = await searchAsset(query);
        setAssetDetail(detail);
        setSelectedFactors(detail.default_selected_factors);
        if (autoRun && detail.default_selected_factors.length > 0) {
          await executeRegression(
            detail.asset.asset_id,
            detail.default_selected_factors,
            includeNonCore
          );
        }
      } catch (err) {
        setAssetDetail(null);
        setRegResult(null);
        if (err instanceof ApiError) {
          setSearchError(err.message);
        } else {
          const isRemoteHost =
            typeof window !== 'undefined' &&
            window.location.hostname !== 'localhost' &&
            window.location.hostname !== '127.0.0.1';
          const hasConfiguredApi = Boolean(import.meta.env.VITE_API_BASE_URL);
          setSearchError(
            isRemoteHost && !hasConfiguredApi
              ? '前端已成功部署上線！目前尚未設定雲端後端網址（請於後端部署完成後，至 Vercel 環境變數設定 VITE_API_BASE_URL 並重新部署）。'
              : '無法連線至後端分析引擎，請確認後端 FastAPI 服務已啟動且 VITE_API_BASE_URL 設定正確。'
          );
        }
      } finally {
        setSearchLoading(false);
      }
    },
    [executeRegression, includeNonCore]
  );

  // Initial warm-up: load factor catalog, health status, and default benchmark ACCY14
  useEffect(() => {
    fetchHealth()
      .then((h) =>
        setHealthInfo({
          seeded_assets: h.seeded_assets,
          latest_macro_month: h.latest_macro_month,
        })
      )
      .catch(() => null);

    fetchFactorCatalog()
      .then(setCatalog)
      .catch(() => null);

    handleSearch('ACCY14', true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleSubmitFactors = () => {
    if (!assetDetail) return;
    executeRegression(assetDetail.asset.asset_id, selectedFactors, includeNonCore);
  };

  const handleRemoveVifFactorAndRerun = (factorToRemove: string) => {
    if (!assetDetail || selectedFactors.length <= 1) return;
    const next = selectedFactors.filter((c) => c !== factorToRemove);
    setSelectedFactors(next);
    executeRegression(assetDetail.asset.asset_id, next, includeNonCore);
  };

  const isLocked = Boolean(searchError) || !assetDetail;

  return (
    <div className="min-h-screen bg-gradient-to-b from-slate-950 via-slate-900 to-slate-950 text-slate-100">
      {/* Top Header */}
      <header className="border-b border-slate-800/80 bg-slate-950/80 backdrop-blur-md">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-4 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-600/20 text-indigo-400 ring-1 ring-indigo-500/40">
              <BarChart3 className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-lg font-bold tracking-tight text-white sm:text-xl">
                台股基金／ETF 歷史板塊歸因與動態賽跑分析
              </h1>
              <p className="text-xs text-slate-400">
                前十大持股核心類股聚合 × 扣除價格漂移主動加減碼 (ΔW_active) × Lag-1 HAC 穩健迴歸
              </p>
            </div>
          </div>

          {healthInfo && (
            <div className="flex items-center gap-2 rounded-lg border border-slate-800 bg-slate-900/90 px-3 py-1.5 text-xs text-slate-300">
              <Server className="h-3.5 w-3.5 text-emerald-400" />
              <span>
                本地資料庫已就緒：<strong>{healthInfo.seeded_assets}</strong> 檔台股基金/ETF（最新月份{' '}
                <strong>{healthInfo.latest_macro_month}</strong>）
              </span>
            </div>
          )}
        </div>
      </header>

      {/* Main Content */}
      <main className="mx-auto max-w-7xl space-y-6 px-4 py-6 sm:px-6">
        {/* Mandatory Top Disclaimer */}
        <DisclaimerBanner />

        {/* Step 1: Asset Search */}
        <Step1AssetSearch
          assetDetail={assetDetail}
          loading={searchLoading}
          errorMsg={searchError}
          onSearch={(q) => handleSearch(q, true)}
        />

        {/* Step 2: Factor Selector */}
        <Step2FactorSelector
          locked={isLocked}
          catalog={catalog}
          assetDetail={assetDetail}
          selectedFactors={selectedFactors}
          includeNonCore={includeNonCore}
          running={regLoading}
          onChangeFactors={setSelectedFactors}
          onChangeIncludeNonCore={setIncludeNonCore}
          onResetDefaults={() => {
            if (assetDetail) {
              setSelectedFactors(assetDetail.default_selected_factors);
            }
          }}
          onSubmit={handleSubmitFactors}
        />

        {regError && (
          <div className="rounded-xl border border-rose-500/50 bg-rose-950/40 px-4 py-3 text-sm text-rose-200">
            迴歸運算錯誤：{regError}
          </div>
        )}

        {/* Step 3 & Step 4 */}
        {!isLocked && regResult && (
          <>
            <Step3RegressionPanel
              result={regResult}
              activeSectorCode={activeSectorCode}
              onSelectSector={setActiveSectorCode}
              onRemoveFactorAndRerun={handleRemoveVifFactorAndRerun}
              canRemoveFactor={selectedFactors.length > 1}
            />

            <Step4RaceChart result={regResult} activeSectorCode={activeSectorCode} />
          </>
        )}
      </main>
    </div>
  );
}
