/**
 * Typed HTTP/JSON API client for Floodline /api/v1/* endpoints (js/api.js).
 *
 * Parses the structured backend error envelope ({ error: { code, message } })
 * as well as FastAPI { detail } responses into user-facing Error instances.
 */

/**
 * Fetch a JSON endpoint and unwrap structured error envelopes on non-2xx status.
 *
 * @template T
 * @param {string} url - Relative API URL under /api/v1/*.
 * @param {RequestInit} [options] - Optional fetch request options.
 * @returns {Promise<T>} Parsed JSON response payload.
 * @throws {Error} When the HTTP response is not OK.
 */
export async function apiJson(url, options) {
  const res = await fetch(url, options);
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const detail =
      (data && data.error && data.error.message) ||
      (data && data.detail) ||
      `HTTP ${res.status}`;
    throw new Error(detail);
  }
  return data;
}

/**
 * Retrieve active mission metadata, sector bounds, and dataset provenance.
 *
 * @returns {Promise<Record<string, any>|null>} Mission payload or null on transient failure.
 */
export function fetchMission() {
  return apiJson('/api/v1/mission').catch(() => null);
}

/**
 * Retrieve the latest Monte Carlo georeferencing evaluation report.
 *
 * @returns {Promise<Record<string, any>|null>} Georef evaluation payload or null if unavailable.
 */
export function fetchGeorefEvaluation() {
  return apiJson('/api/v1/evaluation/georef').catch(() => null);
}

/**
 * Trigger a bounded Monte Carlo georeferencing evaluation re-run.
 *
 * @param {{ seed: number, trials: number }} params - Deterministic seed and trial count per condition.
 * @returns {Promise<Record<string, any>>} Updated georef evaluation report.
 */
export function rerunGeorefEvaluation({ seed, trials }) {
  return apiJson('/api/v1/evaluation/georef', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      seed: Number(seed) || 42,
      trials: Math.min(2000, Math.max(100, Number(trials) || 1000)),
    }),
  });
}

/**
 * Start a new end-to-end Floodline pipeline run.
 *
 * @param {Record<string, any>} [payload={}] - Optional run configuration overrides.
 * @returns {Promise<{ run_id?: string, id?: string, status?: string }>} Initial run handle.
 */
export function startRun(payload = {}) {
  return apiJson('/api/v1/runs', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
}

/**
 * Poll the execution status and stage progress of a pipeline run.
 *
 * @param {string} runId - Unique pipeline run identifier.
 * @returns {Promise<Record<string, any>>} Run status envelope.
 */
export function fetchRunStatus(runId) {
  return apiJson(`/api/v1/runs/${encodeURIComponent(runId)}`);
}

/**
 * Fetch all vector, detection, priority zone, response plan, and agent trace
 * artifacts for a completed run in parallel.
 *
 * @param {string} runId - Completed pipeline run identifier.
 * @returns {Promise<{
 *   layers: Record<string, any>,
 *   detections: { type: string, features: Array<any> },
 *   zones: Array<any>,
 *   plan: Record<string, any>,
 *   trace: Array<any>
 * }>} Normalized run artifacts bundle.
 */
export async function fetchRunArtifacts(runId) {
  const rid = encodeURIComponent(runId);
  const [layers, detections, zonesRes, plan, traceRes] = await Promise.all([
    apiJson(`/api/v1/runs/${rid}/layers`).catch(() => ({})),
    apiJson(`/api/v1/runs/${rid}/detections.geojson`).catch(() => ({
      type: 'FeatureCollection',
      features: [],
    })),
    apiJson(`/api/v1/runs/${rid}/zones`).catch(() => ({ zones: [] })),
    apiJson(`/api/v1/runs/${rid}/plan`).catch(() => ({ assignments: [] })),
    apiJson(`/api/v1/runs/${rid}/trace`).catch(() => ({ entries: [] })),
  ]);

  return {
    layers,
    detections,
    zones: Array.isArray(zonesRes) ? zonesRes : zonesRes.zones || [],
    plan,
    trace: Array.isArray(traceRes)
      ? traceRes
      : traceRes.entries || traceRes.trace || traceRes.agents || [],
  };
}
