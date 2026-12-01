/**
 * Floodline Same-Origin API Client.
 * Connects exclusively to /api/v1/* on the current origin (zero embedded keys or external URLs).
 */

import type {
  AgentTraceEntry,
  DetectionCollection,
  GeorefEvaluationReport,
  MissionMetadata,
  PriorityZone,
  ResourcePlan,
  RunStatusResponse,
} from './types';

async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init);
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const errBody = (await response.json()) as { error?: { message?: string }; detail?: string };
      if (errBody.error?.message) message = errBody.error.message;
      else if (errBody.detail) message = errBody.detail;
    } catch {
      // Fallback to HTTP status message
    }
    throw new Error(message);
  }
  return (await response.json()) as T;
}

export const apiClient = {
  getMission(): Promise<MissionMetadata> {
    return fetchJson<MissionMetadata>('/api/v1/mission');
  },

  startRun(): Promise<RunStatusResponse> {
    return fetchJson<RunStatusResponse>('/api/v1/runs', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({}),
    });
  },

  getRunStatus(runId: string): Promise<RunStatusResponse> {
    return fetchJson<RunStatusResponse>(`/api/v1/runs/${encodeURIComponent(runId)}`);
  },

  getDetections(runId: string): Promise<DetectionCollection> {
    return fetchJson<DetectionCollection>(`/api/v1/runs/${encodeURIComponent(runId)}/detections.geojson`);
  },

  getZones(runId: string): Promise<{ zones: PriorityZone[] }> {
    return fetchJson<{ zones: PriorityZone[] }>(`/api/v1/runs/${encodeURIComponent(runId)}/zones`);
  },

  getPlan(runId: string): Promise<ResourcePlan> {
    return fetchJson<ResourcePlan>(`/api/v1/runs/${encodeURIComponent(runId)}/plan`);
  },

  getTrace(runId: string): Promise<{ entries: AgentTraceEntry[] }> {
    return fetchJson<{ entries: AgentTraceEntry[] }>(`/api/v1/runs/${encodeURIComponent(runId)}/trace`);
  },

  getGeorefEvaluation(): Promise<GeorefEvaluationReport> {
    return fetchJson<GeorefEvaluationReport>('/api/v1/evaluation/georef');
  },

  rerunGeorefEvaluation(seed: number, trials: number): Promise<GeorefEvaluationReport> {
    return fetchJson<GeorefEvaluationReport>('/api/v1/evaluation/georef', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ seed, trials }),
    });
  },
};
