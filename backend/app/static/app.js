/**
 * Floodline Field-Operations Console Orchestrator & Hash Router (app.js).
 *
 * Strict-CSP ES module entry point (zero inline scripts/styles, zero external CDNs).
 * Coordinates central state, mission strip metadata, pipeline runs, layer toggles,
 * and hash-route dispatch across js/views_console.js and js/views_ops.js.
 */

import { announce, bindKeyboard, focusRouteHeading, initTheme } from './js/a11y.js';
import { fetchGeorefEvaluation, fetchMission, fetchRunArtifacts, fetchRunStatus, startRun } from './js/api.js';
import { clear, el } from './js/dom.js';
import { renderConsoleView, renderVideoView } from './js/views_console.js';
import { renderAccuracyView, renderExportsView, renderLedgerView, renderPlanView, renderSitrepView } from './js/views_ops.js';

/** Route table mapping hash slugs to document titles, headings, and view renderers. */
const ROUTES = {
  console: { title: 'Console — Floodline', heading: 'Field Operations Console', render: renderConsoleView },
  video: { title: 'Video — Floodline', heading: 'Annotated UAV Video and Detections', render: renderVideoView },
  ledger: { title: 'Agent Ledger — Floodline', heading: 'Agent Execution Ledger', render: renderLedgerView },
  plan: { title: 'Resource Plan — Floodline', heading: 'Resource Deployment Manifest', render: renderPlanView },
  accuracy: { title: 'Georeferencing Accuracy — Floodline', heading: 'Georeferencing Accuracy Evaluation', render: renderAccuracyView },
  exports: { title: 'Data and Exports — Floodline', heading: 'Data Products and Provenance', render: renderExportsView },
  sitrep: { title: 'SITREP — Floodline', heading: 'Situation Report (SITREP)', render: renderSitrepView },
};

/** Central client-side state shared across all views and map/video widgets. */
const state = {
  route: 'console',
  mission: null,
  runId: null,
  runStatus: 'idle',
  runProgress: null,
  layers: null,
  detections: null,
  zones: [],
  plan: null,
  trace: [],
  evaluation: null,
  selectedZoneId: null,
  selectedDetectionId: null,
  selectedAssignmentId: null,
  errorMessage: null,
  visibility: {
    flood: true,
    buildings: true,
    roads: true,
    facilities: true,
    detections: true,
    zones: true,
    routes: true,
  },
  activeMap: null,
  activeVideoEl: null,
};

const ctx = { state, render: renderCurrentView };

/** Update the mission strip status pill text. */
function setStatus(label) {
  const statusEl = document.getElementById('meta-status');
  if (statusEl) statusEl.textContent = String(label).toUpperCase();
}

/** Resolve the active route slug from pathname (/sitrep) or URL hash. */
function getRouteFromLocation() {
  if (window.location.pathname === '/sitrep') return 'sitrep';
  const raw = (window.location.hash || '#console').replace(/^#\/?/, '').toLowerCase();
  return ROUTES[raw] ? raw : 'console';
}

/** Sync aria-current="page" on the left-rail navigation links. */
function updateNavHighlight() {
  document.querySelectorAll('#primary-nav a[data-route]').forEach((a) => {
    if (a.getAttribute('data-route') === state.route) a.setAttribute('aria-current', 'page');
    else a.removeAttribute('aria-current');
  });
}

/** Populate the persistent top mission strip from loaded mission metadata. */
function updateMissionStrip() {
  const m = state.mission || {};
  const idEl = document.getElementById('meta-mission-id');
  const areaEl = document.getElementById('meta-area-name');
  const tsEl = document.getElementById('meta-timestamps');
  const provEl = document.getElementById('meta-provenance');
  const backendEl = document.getElementById('meta-backend');

  if (idEl) idEl.textContent = `MISSION: ${m.mission_id || m.id || 'DEMO-ADYAR'}`;
  if (areaEl) areaEl.textContent = m.area_name || m.name || 'Adyar South Survey Sector';

  const beforeTs = (m.before_timestamp_utc || (m.satellite && m.satellite.before_timestamp_utc) || '--').slice(0, 10);
  const afterTs = (m.after_timestamp_utc || (m.satellite && m.satellite.after_timestamp_utc) || '--').slice(0, 10);
  if (tsEl) tsEl.textContent = `SAT: ${beforeTs} -> ${afterTs}`;

  const prov = String(m.provenance || 'simulated').toLowerCase();
  if (provEl) {
    provEl.textContent = prov.toUpperCase();
    provEl.className = prov === 'real' ? 'badge badge-real' : 'badge badge-simulated';
  }
  if (backendEl) {
    backendEl.textContent = `DETECTOR: ${String(m.detector_backend || m.backend || 'reference').toUpperCase()}`;
  }
}

/** Render the active route into #view-root and optionally move focus to its heading. */
function renderCurrentView(moveFocus) {
  const root = document.getElementById('view-root');
  if (!root) return;
  clear(root);
  state.activeMap = null;
  state.activeVideoEl = null;

  const meta = ROUTES[state.route] || ROUTES.console;
  document.title = meta.title;
  updateNavHighlight();

  const header = el('div', { class: 'view-header' });
  const h1 = el('h1', { tabindex: '-1', id: 'view-heading' }, meta.heading);
  header.appendChild(h1);
  if (state.runId) header.appendChild(el('span', { class: 'mono muted' }, `RUN ${state.runId.slice(0, 12)}`));
  root.appendChild(header);

  if (state.errorMessage) {
    root.appendChild(el('div', { class: 'status-notice status-notice-error', role: 'alert' }, state.errorMessage));
  }

  meta.render(root, ctx);
  if (moveFocus) focusRouteHeading(h1);
}

/** Load initial mission metadata and georeferencing evaluation report in parallel. */
async function loadMissionAndEval() {
  try {
    const [mission, evaluation] = await Promise.all([fetchMission(), fetchGeorefEvaluation()]);
    if (mission) {
      state.mission = mission;
      updateMissionStrip();
    }
    if (evaluation) state.evaluation = evaluation;
    renderCurrentView(false);
  } catch (err) {
    state.errorMessage = err.message;
    renderCurrentView(false);
  }
}

/** Start a demo pipeline run, poll until completion, and hydrate all run artifacts. */
async function runDemoMission() {
  const runBtn = document.getElementById('btn-run-demo');
  if (runBtn) runBtn.disabled = true;
  state.errorMessage = null;
  state.runStatus = 'running';
  setStatus('RUNNING');
  announce('Starting demo mission pipeline.');

  try {
    const start = await startRun({});
    state.runId = start.run_id || start.id;
    let status = String(start.status || 'running').toLowerCase();

    let attempts = 0;
    while (!['completed', 'ready', 'succeeded', 'done', 'failed'].includes(status) && attempts < 90) {
      await new Promise((r) => window.setTimeout(r, 500));
      const poll = await fetchRunStatus(state.runId);
      status = String(poll.status || 'running').toLowerCase();
      state.runProgress = poll.stages || poll.progress || null;
      setStatus(poll.current_stage ? `RUN: ${poll.current_stage}` : status);
      attempts += 1;
    }

    if (status === 'failed') throw new Error('Mission pipeline failed during execution.');

    const artifacts = await fetchRunArtifacts(state.runId);
    Object.assign(state, {
      layers: artifacts.layers,
      detections: artifacts.detections,
      zones: artifacts.zones,
      plan: artifacts.plan,
      trace: artifacts.trace,
      runStatus: 'ready',
    });

    if (state.zones.length > 0 && !state.selectedZoneId) {
      state.selectedZoneId = state.zones[0].zone_id || state.zones[0].id;
    }

    setStatus('READY');
    announce(`Demo mission complete. ${state.zones.length} priority zones identified.`);
    renderCurrentView(false);
  } catch (err) {
    state.runStatus = 'error';
    state.errorMessage = err.message;
    setStatus('ERROR');
    announce(`Mission error: ${err.message}`);
    renderCurrentView(false);
  } finally {
    if (runBtn) runBtn.disabled = false;
  }
}

/** Bind left-rail map layer visibility checkboxes to the active VectorMap instance. */
function bindLayerToggles() {
  const container = document.getElementById('layer-toggles');
  if (!container) return;
  container.addEventListener('change', (e) => {
    const input = e.target;
    if (!input || input.tagName !== 'INPUT') return;
    const layer = input.getAttribute('data-layer');
    if (!layer) return;
    state.visibility[layer] = Boolean(input.checked);
    if (state.activeMap) state.activeMap.setData({ visibility: Object.assign({}, state.visibility) });
    announce(`${layer} layer ${input.checked ? 'visible' : 'hidden'}.`);
  });
}

/** Bootstrap the console application once the DOM is parsed. */
function init() {
  initTheme();
  bindLayerToggles();
  bindKeyboard({
    getState: () => state,
    onSelectZone: (zoneId) => {
      state.selectedZoneId = zoneId;
      announce(`Selected priority zone ${zoneId}.`);
      renderCurrentView(false);
    },
  });

  const runBtn = document.getElementById('btn-run-demo');
  if (runBtn) runBtn.addEventListener('click', runDemoMission);

  state.route = getRouteFromLocation();
  renderCurrentView(false);

  window.addEventListener('hashchange', () => {
    state.route = getRouteFromLocation();
    renderCurrentView(true);
  });

  loadMissionAndEval();
}

if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
else init();
