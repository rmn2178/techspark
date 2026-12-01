/**
 * Floodline API TypeScript Contracts (strict mode).
 * Mirrors backend/app/api/schemas.py and RFC 7946 GeoJSON structures.
 */

export type Provenance = 'real' | 'simulated';
export type DetectorBackend = 'onnx' | 'gemini' | 'reference';
export type SeverityLevel = 'none' | 'minor' | 'major' | 'inundated';

export interface MissionMetadata {
  mission_id: string;
  area_name: string;
  before_timestamp_utc: string;
  after_timestamp_utc: string;
  provenance: Provenance;
  detector_backend: DetectorBackend;
}

export interface RunStatusResponse {
  run_id: string;
  status: 'queued' | 'running' | 'completed' | 'ready' | 'failed';
  current_stage?: string;
}

export interface DetectionProperties {
  id: string;
  class: 'person' | 'vehicle' | 'building' | string;
  confidence: number;
  bbox_px: [number, number, number, number];
  frame_index: number;
  video_time_s: number;
  timestamp_utc: string;
  source: string;
  track_id?: string | number;
  severity?: SeverityLevel;
  zone_id?: string;
  provenance: Provenance;
  backend: DetectorBackend;
}

export interface DetectionFeature {
  type: 'Feature';
  geometry: {
    type: 'Point';
    coordinates: [number, number];
  };
  properties: DetectionProperties;
}

export interface DetectionCollection {
  type: 'FeatureCollection';
  features: DetectionFeature[];
}

export interface PriorityZone {
  zone_id: string;
  rank: number;
  score: number;
  centroid_lat_deg: number;
  centroid_lon_deg: number;
  exposed_people_est: number;
  isolated: boolean;
  contributions: Record<string, number>;
  rationale?: string;
  sensitivity_note?: string;
}

export interface ResourceAssignment {
  unit_id: string;
  mobility: 'road' | 'boat' | 'air';
  depot: string;
  zone_id: string;
  route_length_m: number;
  eta_min: number;
  capacity: number;
  rationale: string;
  rationale_source?: 'Gemini' | 'template';
  constraint_checks: string[];
}

export interface ResourcePlan {
  assignments: ResourceAssignment[];
}

export interface AgentTraceEntry {
  agent_name: string;
  mode: 'Gemini' | 'template' | 'deterministic' | string;
  tools_used: string[];
  duration_ms: number;
  status: string;
  verifier_result: string;
  input_summary: Record<string, unknown>;
  output_summary: Record<string, unknown>;
}

export interface GeorefCondition {
  altitude_m: number;
  off_nadir_deg: number;
  mean_m: number;
  median_m: number;
  p95_m: number;
  rmse_m: number;
  passed: boolean;
  cdf?: Array<[number, number]>;
}

export interface GeorefEvaluationReport {
  provenance: Provenance;
  target_mean_error_m: number;
  seed: number;
  trials_per_condition: number;
  noise_model: string | Record<string, unknown>;
  verdict: string;
  conditions: GeorefCondition[];
}
