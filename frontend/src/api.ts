import type {
  AssetDetailResponse,
  FactorCatalogItem,
  RegressionRunResponse,
} from './types';

const DEFAULT_API_BASE =
  typeof window !== 'undefined' &&
  window.location.hostname !== 'localhost' &&
  window.location.hostname !== '127.0.0.1'
    ? ''
    : 'http://127.0.0.1:18741';

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? DEFAULT_API_BASE).replace(/\/+$/, '');

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function handleResponse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let msg = `HTTP Error ${res.status}`;
    try {
      const body = await res.json();
      if (body?.detail) {
        msg = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail);
      }
    } catch {
      // ignore json parse failure
    }
    throw new ApiError(res.status, msg);
  }
  return res.json() as Promise<T>;
}

export async function fetchHealth(): Promise<{ status: string; seeded_assets: number; latest_macro_month: string | null }> {
  const res = await fetch(`${API_BASE}/api/health`);
  return handleResponse(res);
}

export async function fetchFactorCatalog(): Promise<FactorCatalogItem[]> {
  const res = await fetch(`${API_BASE}/api/factors`);
  return handleResponse(res);
}

export async function searchAsset(query: string): Promise<AssetDetailResponse> {
  const res = await fetch(`${API_BASE}/api/assets/search?q=${encodeURIComponent(query.trim())}`);
  return handleResponse(res);
}

export async function runRegression(params: {
  asset_id: string;
  target_sector?: string;
  factors: string[];
  include_non_core?: boolean;
}): Promise<RegressionRunResponse> {
  const res = await fetch(`${API_BASE}/api/regression/run`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      asset_id: params.asset_id,
      target_sector: params.target_sector || 'ALL_TOP',
      factors: params.factors,
      include_non_core: params.include_non_core ?? true,
    }),
  });
  return handleResponse(res);
}
