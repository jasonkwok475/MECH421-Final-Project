import type {
  AScan, AScanOptions, AnalysisConfig, AnalysisConfigResponse, CalibrateResponse, RobustResult, CompareRequest, ThicknessRequest, ThicknessTrack, CompareResponse, Composition, FitParams, FitResponse, LibraryNode, MockScene, PortInfo,
  Prediction, RecordingStatus, RefKind, SessionInfo, SessionStartRequest, Status, Sweep,
  SubstrateInfo, SweepSettings, Waterfall,
} from './types'

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(`/api${path}`, {
    method,
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`
    try {
      const j = await res.json()
      if (j?.detail) detail = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail)
    } catch {
      /* not JSON */
    }
    throw new Error(detail)
  }
  return res.json() as Promise<T>
}

const q = (params: Record<string, string | number | boolean>) =>
  '?' + new URLSearchParams(Object.entries(params).map(([k, v]) => [k, String(v)])).toString()

export const api = {
  health: () => request<{ ok: boolean }>('GET', '/health'),
  ports: () => request<PortInfo[]>('GET', '/ports'),
  status: () => request<Status>('GET', '/status'),
  connect: (port: string, maxPointsPerScan: number) =>
    request<Status>('POST', '/connect', { port, max_points_per_scan: maxPointsPerScan }),
  disconnect: () => request<Status>('POST', '/disconnect'),
  sweep: (s: SweepSettings) => request<Sweep>('POST', '/sweep', s),
  getSweep: (id: string) => request<Sweep>('GET', `/sweeps/${id}`),

  setReference: (kind: RefKind, sweepId?: string) =>
    request<Status>('POST', `/references/${kind}`, { sweep_id: sweepId ?? null }),
  setReferenceFromLibrary: (kind: RefKind, path: string, index?: number | null, average = false) =>
    request<Status>('POST', `/references/${kind}`, { path, index: index ?? null, average }),
  clearReference: (kind: RefKind) => request<Status>('DELETE', `/references/${kind}`),

  ascan: (sweepId: string, o: AScanOptions) =>
    request<AScan>('POST', '/ascan', { sweep_id: sweepId, ...o }),
  save: (name: string, folder: string, sweepId: string, notes: string) =>
    request<LibraryNode>('POST', '/measurements', { name, folder, sweep_id: sweepId, notes }),

  startSession: (r: SessionStartRequest) => request<RecordingStatus>('POST', '/sessions/start', r),
  stopSession: () => request<RecordingStatus>('POST', '/sessions/stop'),
  activeSession: () => request<RecordingStatus | { active: false }>('GET', '/sessions/active'),

  library: () => request<LibraryNode>('GET', '/library'),
  newFolder: (path: string) => request<LibraryNode>('POST', '/library/folders', { path }),
  move: (path: string, destFolder: string, newName?: string) =>
    request<LibraryNode>('POST', '/library/move', { path, dest_folder: destFolder, new_name: newName ?? null }),
  trash: (path: string) => request<{ trashed: string }>('POST', '/library/trash', { path }),
  session: (path: string) => request<SessionInfo>('GET', `/library/session${q({ path })}`),
  load: (path: string, index?: number | null, average = false) =>
    request<Sweep>('POST', '/library/load', { path, index: index ?? null, average }),
  waterfall: (path: string, maxRange: number, subtractBg: boolean) =>
    request<Waterfall>('GET', `/library/waterfall${q({ path, max_range_m: maxRange, subtract_background: subtractBg })}`),

  substrates: () => request<Record<string, SubstrateInfo>>('GET', '/permittivity/substrates'),
  analysisConfig: () => request<AnalysisConfigResponse>('GET', '/analysis/config'),
  saveAnalysisConfig: (c: Partial<AnalysisConfig>) => request<AnalysisConfigResponse>('PUT', '/analysis/config', c),
  calibrateRange: (points: { path: string; height_m: number }[], background_path: string, apply: boolean, r_min_m = 0.3) =>
    request<CalibrateResponse>('POST', '/analysis/calibrate_range', { points, background_path, apply, r_min_m }),
  robustThickness: (r: { target_path: string; background_path: string; background2_path: string | null; plate_path: string | null; save: boolean }) =>
    request<RobustResult>('POST', '/analysis/thickness', r),
  thickness: (r: ThicknessRequest) => request<ThicknessTrack>('POST', '/library/thickness', r),
  compare: (r: CompareRequest) => request<CompareResponse>('POST', '/compare', r),
  fit: (p: FitParams) => request<FitResponse>('POST', '/permittivity/fit', p),
  composition: (eps_r: number, tan_d: number | null, freq_hz: number) =>
    request<Composition>('POST', '/permittivity/composition', { eps_r, tan_d, freq_hz }),
  predict: (air: number, water: number, freq_hz: number) =>
    request<Prediction>('POST', '/permittivity/predict', { air_fraction: air, water_fraction: water, freq_hz }),

  mockScene: (scene: Partial<MockScene>) => request<Record<string, unknown>>('POST', '/mock/scene', scene),
}

/** All scans and sessions in the library, flattened (for pickers). */
export function flattenLibrary(n: LibraryNode, out: LibraryNode[] = []): LibraryNode[] {
  if (n.type !== 'folder') out.push(n)
  n.children?.forEach((c) => flattenLibrary(c, out))
  return out
}

export function flattenFolders(n: LibraryNode, out: string[] = []): string[] {
  if (n.type === 'folder') {
    out.push(n.path)
    n.children?.forEach((c) => flattenFolders(c, out))
  }
  return out
}
