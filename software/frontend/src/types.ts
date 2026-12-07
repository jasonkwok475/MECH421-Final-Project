export interface PortInfo {
  device: string
  description: string
  hwid: string
  likely_nanovna: boolean
}

export interface SweepSettings {
  start_hz: number
  stop_hz: number
  points: number
  averages: number
}

export interface SweepSummary {
  id: string
  timestamp: string
  source: string
  label: string | null
  settings: SweepSettings
  points: number
}

export interface Sweep extends SweepSummary {
  freq_hz: number[]
  s11: { re: number[]; im: number[] }
  s21: { re: number[]; im: number[] }
  s11_db: number[]
  s21_db: number[]
  swr: number[]
}

export interface ReferenceInfo extends SweepSummary {
  /** Where it came from: "sweep <id>" or a library path such as "refs/sky.s2p" */
  source: string
}

export interface Status {
  connected: boolean
  port: string | null
  kind: string | null
  info: Record<string, unknown> | null
  references: Partial<Record<RefKind, ReferenceInfo>>
  sweep_count: number
  data_dir: string
  recording: RecordingStatus | null
}

export interface RecordingStatus {
  active: boolean
  path: string
  name: string
  count: number
  started: string
  stopped: string | null
  elapsed_s: number | null
  interval_s: number
  max_sweeps: number | null
  max_duration_s: number | null
  last_sweep_id: string | null
  error: string | null
  stop_reason: string | null
  references: Record<string, string>
}

export interface SessionStartRequest {
  name: string
  folder: string
  notes: string
  sweep: SweepSettings
  interval_s: number
  max_sweeps: number | null
  max_duration_s: number | null
  save_references: boolean
}

export type NodeType = 'folder' | 'scan' | 'session'

export interface LibraryNode {
  name: string
  path: string
  type: NodeType
  children?: LibraryNode[]
  meta?: {
    timestamp: string | null
    notes: string
    points: number | null
    settings: SweepSettings | null
    sweep_count?: number
    stopped?: string | null
    interval_s?: number
  }
}

export interface SessionInfo extends LibraryNode {
  session: Record<string, unknown>
  sweeps: { index: number; timestamp: string; file: string; elapsed_s: number }[]
  references: string[]
}

export interface Waterfall {
  path: string
  range_m: number[]
  elapsed_s: number[]
  index: number[]
  mag_db: number[][]
  background: string | null
  step: number
  total_sweeps: number
}

export interface FitParams {
  sweep_id: string
  height_m: number
  d_min: number
  d_max: number
  f_min_hz: number
  f_max_hz: number
  fit_amplitude: boolean
  known_thickness_m: number | null
  water_temp_c: number
  substrate: Substrate
  substrate_eps: number | null
  substrate_tan_d: number | null
  gap_m: number
  fit_gap: boolean
  gap_max_m: number
}

export type Substrate = 'water' | 'concrete' | 'air' | 'metal' | 'custom'

export interface SubstrateInfo {
  eps_r: number | null
  tan_d: number | null
  note: string
}

export interface ComparePeak {
  range_m: number
  db: number
  prominence_db: number
}

export interface CompareItemResult {
  path: string
  kind: string
  label: string
  index: number | null
  n_averaged: number
  background: string | null
  range_m: number[]
  mag_db: number[]
  peaks: ComparePeak[]
  waterfall: Waterfall | null
}

export interface CompareRequest {
  items: { path: string; index: number | null }[]
  param: 's11' | 's21'
  background: 'reference' | 'none' | 'item'
  background_path: string | null
  max_range_m: number
  min_range_m: number
  waterfall_rows: number
  min_prominence_db: number
}

export interface CompareResponse {
  items: CompareItemResult[]
  max_db: number
  param: string
}

export interface Composition {
  eps_r: number
  tan_d: number | null
  air_fraction: number
  water_fraction: number | null
  density_g_cm3: number
  ice_type: string
  note: string
}

export interface FitResponse {
  sweep_id: string
  fit: {
    eps_r: number
    eps_r_std: number
    tan_d: number
    tan_d_std: number
    thickness_m: number
    thickness_m_std: number
    gap_m: number
    gap_m_std: number
    substrate: Substrate
    dh_m: number
    amplitude: number
    residual_rel: number
    n_points: number
    f_min_hz: number
    f_max_hz: number
    converged: boolean
  }
  composition: Composition
  curves: {
    freq_hz: number[]
    measured_db: number[]
    model_db: number[]
    range_m: number[]
    measured_ascan_db: number[]
    model_ascan_db: number[]
  }
  warnings: string[]
  background_subtracted: boolean
}

export interface Prediction {
  eps_r: number
  tan_d: number
  air_fraction: number
  water_fraction: number
  density_g_cm3: number
  ice_type: string
  note: string
  velocity_m_ns: number
  curves: { air_fraction: number[]; series: { water_fraction: number; eps_r: number[] }[] }
}

export type RefKind = 'background' | 'plate'

export interface Picks {
  surface_ns: number
  bottom_ns: number | null
  surface_db: number
  bottom_db: number | null
  delay_ns: number | null
  thickness_m: number | null
  eps_r: number
  eps_source: 'assumed' | 'plate'
}

export interface AScanOptions {
  param: 's11' | 's21'
  subtract_background: boolean
  use_plate_for_eps: boolean
  window: 'hann' | 'hamming' | 'blackman' | 'rect'
  gate_ns: number
  eps_r: number
  max_range_m: number
  min_sep_ns: number
}

export interface AScan {
  sweep_id: string
  t_ns: number[]
  range_m: number[]
  mag_db: number[]
  picks: Picks | null
  warnings: string[]
  background_subtracted: boolean
}

export type SceneKind = 'sky' | 'plate' | 'ice'

export interface MockScene {
  kind: SceneKind
  distance_m: number
  ice_thickness_m: number
  eps_ice: number
  tan_d_ice: number
  noise: number
}

export interface ThicknessRequest {
  path: string
  background: 'auto' | 'reference' | 'session' | 'item' | 'none'
  background_path: string | null
  f_min_hz: number
  f_max_hz: number
  block_sweeps: number
  r_min_m: number
  r_max_m: number
  eps_r: number
  min_sep_m: number
  prominence_db: number
  gated: boolean
}

export interface ThicknessTrack {
  path: string
  background: string | null
  band_hz: [number, number]
  eps_r: number
  block_sweeps: number
  elapsed_s: number[]
  first_index: number[]
  last_index: number[]
  top_m: (number | null)[]
  top_db: (number | null)[]
  bottom_m: (number | null)[]
  bottom_db: (number | null)[]
  thickness_m: (number | null)[]
  summary: {
    points: number
    with_two_echoes: number
    median_m: number | null
    spread_m: number | null
    rate_m_per_h: number | null
    moved_blocks?: number
  }
  moved?: boolean[]
  gated?: boolean
  control?: boolean
  config_digest?: string | null
}

export interface AnalysisConfig {
  antenna_height_m: number | null
  range_offset_m: number
  surface_tol_m: number
  eps_r: number
  eps_min: number
  eps_max: number
  d_min_m: number
  d_max_m: number
  s11_max: number
  noise_max_db: number
  match_db: number
  bad_run: number
  f_lo_steps_hz: number[]
  f_hi_steps_hz: number[]
  windows: string[]
  control_margin_db: number
  prominence_db: number
  resolve_fraction: number
  block_sweeps: number
  max_jump_m: number
}

export interface AnalysisConfigResponse {
  config: AnalysisConfig
  digest: string
  file: string
  saved: boolean
}

export interface BandInfo {
  f_lo_hz: number
  f_hi_hz: number
  bad_points_hz: number[]
  reasons: string[]
}

export interface CalibrateResponse {
  points: { path: string; label: string; height_m: number; distance_m: number; echo_db: number }[]
  fit: { offset_m: number; slope: number; residuals_m: number[]; note?: string }
  band: BandInfo
  applied: boolean
  config_digest: string
}

export interface RobustCombo {
  f_lo_hz: number
  f_hi_hz: number
  window: string
  top_m: number | null
  bottom_m: number | null
  gap_m: number | null
}

export interface EchoFit {
  one_echo: { shift_m: number; amp: number; misfit: number }
  two_echo: {
    shift_m: number; gap_m: number; amp_top: number; amp_bottom: number; bottom_over_top_db: number
    misfit: number; thickness_m: number; thickness_range_m: [number, number]; eps_from_top_amp: number
  }
  delta_bic: number
  two_echoes_preferred: boolean
}

export interface RobustResult {
  config: AnalysisConfig
  config_digest: string
  band: BandInfo
  controls: string[]
  gates: { surface_m: [number, number] }
  summary: {
    combinations: number
    resolved: number
    fraction_resolved: number
    surface_found: number
    surface_median_m: number | null
    verdict: string
    gap_median_m?: number
    gap_p05_m?: number
    gap_p95_m?: number
    thickness_median_m?: number
    thickness_p05_m?: number
    thickness_p95_m?: number
  }
  combos: RobustCombo[]
  plot: { range_m: number[]; target_db: number[]; control_db: number[] | null; window: string }
  echo_fit: EchoFit | null
  warnings: string[]
  target: string
  target_sweeps: number
  background: string
  saved_to?: string
}
