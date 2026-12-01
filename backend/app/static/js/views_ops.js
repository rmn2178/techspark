/**
 * Operations views for Floodline (js/views_ops.js).
 *
 * Renders the five secondary operational views:
 * - Agent Ledger: six-agent trace table with mode/source badges and expandable I/O.
 * - Plan: resource deployment manifest synced to the route verification map.
 * - Accuracy: Monte Carlo georeferencing verdict, bounded re-run form, SVG CDF, and stats table.
 * - Data & Exports: direct download links and dataset provenance ledger.
 * - SITREP: one-page printable situation report.
 */

import { announce } from './a11y.js';
import { rerunGeorefEvaluation } from './api.js';
import { badge, el, formatNum } from './dom.js';
import { computeSummaryCounts, createMapPanel } from './views_console.js';

/**
 * Render the Agent Execution Ledger view displaying every specialist agent's
 * mode, tool calls, timing, verification check, and inspectable I/O JSON.
 *
 * @param {HTMLElement} root - View container element.
 * @param {{ state: Record<string, any> }} ctx - App state context.
 * @returns {void}
 */
export function renderLedgerView(root, ctx) {
  const { state } = ctx;
  const panel = el('section', { class: 'panel', 'aria-label': 'Agent execution ledger' });
  const header = el('div', { class: 'panel-header' });
  header.appendChild(el('h2', null, 'Six-Agent Pipeline Trace'));
  header.appendChild(
    el('span', { class: 'label-caps' }, 'Deterministic core + Gemini interpretation + Verifier')
  );
  panel.appendChild(header);

  if (state.trace.length === 0) {
    const body = el('div', { class: 'panel-body' });
    body.appendChild(
      el(
        'p',
        { class: 'muted' },
        'No agent trace recorded yet. Run the demo mission to inspect all six specialised agents.'
      )
    );
    panel.appendChild(body);
    root.appendChild(panel);
    return;
  }

  const wrap = el('div', { class: 'table-wrap' });
  const table = el('table', { class: 'data-table' });
  const thead = el('thead');
  const hr = el('tr');
  ['Agent', 'Mode / Source', 'Tools Used', 'Duration', 'Status', 'Verifier Check', 'I/O Summary'].forEach(
    (h) => hr.appendChild(el('th', null, h))
  );
  thead.appendChild(hr);
  table.appendChild(thead);

  const tbody = el('tbody');
  state.trace.forEach((entry) => {
    const tr = el('tr');
    tr.appendChild(el('td', { class: 'mono' }, entry.agent_name || entry.agent || entry.name || '--'));

    const modeCell = el('td');
    const modeRaw = String(
      entry.mode || entry.rationale_source || (entry.used_gemini ? 'Gemini' : 'template')
    ).trim();
    const isGemini = modeRaw.toLowerCase().includes('gemini');
    modeCell.appendChild(badge(isGemini ? 'Gemini' : modeRaw, isGemini ? 'badge-ok' : ''));
    tr.appendChild(modeCell);

    const tools = Array.isArray(entry.tools_used || entry.tools)
      ? (entry.tools_used || entry.tools).join(', ')
      : String(entry.tools || '--');
    tr.appendChild(el('td', { class: 'mono' }, tools || '--'));

    const durMs =
      entry.duration_ms ?? (typeof entry.duration_s === 'number' ? entry.duration_s * 1000 : null);
    tr.appendChild(el('td', { class: 'num' }, durMs !== null ? `${Math.round(durMs)} ms` : '--'));

    const st = String(entry.status || 'ok');
    const stCell = el('td');
    const okStatus = st === 'ok' || st === 'passed' || st === 'completed';
    stCell.appendChild(badge(st, okStatus ? 'badge-ok' : 'badge-warn'));
    tr.appendChild(stCell);

    const ver =
      entry.verifier_result ||
      entry.verifier_check ||
      (entry.verified === true ? 'PASS' : entry.verified === false ? 'FAIL' : '--');
    tr.appendChild(el('td', { class: 'mono' }, String(ver)));

    const ioCell = el('td');
    const details = el('details');
    details.appendChild(el('summary', null, 'Inspect I/O'));
    const pre = el('div', { class: 'ledger-details' });
    const summaryObj = {
      input: entry.input_summary || entry.inputs || {},
      output: entry.output_summary || entry.outputs || {},
    };
    pre.textContent = JSON.stringify(summaryObj, null, 2);
    details.appendChild(pre);
    ioCell.appendChild(details);
    tr.appendChild(ioCell);

    tbody.appendChild(tr);
  });

  table.appendChild(tbody);
  wrap.appendChild(table);
  panel.appendChild(wrap);
  root.appendChild(panel);
}

/**
 * Render the Resource Deployment Plan view with a clickable/focusable manifest
 * table that highlights the selected unit's route on the companion vector map.
 *
 * @param {HTMLElement} root - View container element.
 * @param {{ state: Record<string, any>, render: (moveFocus: boolean) => void }} ctx - App state & re-render handle.
 * @returns {void}
 */
export function renderPlanView(root, ctx) {
  const { state } = ctx;
  const assignments = (state.plan && state.plan.assignments) || [];
  const grid = el('div', { class: 'split-grid' });

  const manifest = el('section', { class: 'panel', 'aria-label': 'Resource deployment manifest' });
  const header = el('div', { class: 'panel-header' });
  header.appendChild(el('h2', null, 'Deployment Manifest'));
  header.appendChild(badge('SAMPLE UNITS', 'badge-simulated'));
  manifest.appendChild(header);

  if (assignments.length === 0) {
    const body = el('div', { class: 'panel-body' });
    body.appendChild(
      el(
        'p',
        { class: 'muted' },
        'No resource assignments generated yet. Run the demo mission to compute optimal unit routing.'
      )
    );
    manifest.appendChild(body);
  } else {
    const wrap = el('div', { class: 'table-wrap' });
    const table = el('table', { class: 'data-table' });
    const thead = el('thead');
    const hr = el('tr');
    ['Unit', 'Mobility', 'Depot -> Zone', 'Route (m)', 'ETA (min)', 'Cap', 'Rationale', 'Constraints'].forEach(
      (h) => hr.appendChild(el('th', null, h))
    );
    thead.appendChild(hr);
    table.appendChild(thead);

    const tbody = el('tbody');
    assignments.forEach((a) => {
      const aid = a.unit_id || a.id;
      const isSel = state.selectedAssignmentId === aid;
      const tr = el('tr', {
        class: isSel ? 'row-clickable row-selected' : 'row-clickable',
        tabindex: '0',
        'aria-selected': String(isSel),
      });
      tr.appendChild(el('td', { class: 'mono' }, aid || '--'));
      tr.appendChild(el('td', { class: 'mono' }, a.mobility || a.unit_type || '--'));
      tr.appendChild(el('td', { class: 'mono' }, `${a.depot || a.origin || 'Depot'} -> ${a.zone_id || '--'}`));
      tr.appendChild(
        el('td', { class: 'num' }, a.route_length_m !== undefined ? Math.round(Number(a.route_length_m)) : '--')
      );
      tr.appendChild(el('td', { class: 'num' }, formatNum(a.eta_min, 1)));
      tr.appendChild(el('td', { class: 'num' }, a.capacity !== undefined ? String(a.capacity) : '--'));

      const ratTd = el('td');
      ratTd.appendChild(el('div', null, a.rationale || '--'));
      if (a.rationale_source) {
        ratTd.appendChild(badge(a.rationale_source));
      }
      tr.appendChild(ratTd);

      const checks = Array.isArray(a.constraint_checks)
        ? a.constraint_checks.join('; ')
        : a.constraints_passed === true
          ? 'All checks passed'
          : String(a.constraint_checks || 'Verified');
      tr.appendChild(el('td', { class: 'mono' }, checks));

      const highlight = () => {
        state.selectedAssignmentId = aid;
        if (state.activeMap) {
          state.activeMap.setData({ selectedAssignmentId: aid });
        }
        tbody.querySelectorAll('tr').forEach((row) => {
          row.className = 'row-clickable';
          row.setAttribute('aria-selected', 'false');
        });
        tr.className = 'row-clickable row-selected';
        tr.setAttribute('aria-selected', 'true');
        announce(`Highlighted route for unit ${aid} to zone ${a.zone_id || ''}.`);
      };
      tr.addEventListener('click', highlight);
      tr.addEventListener('focus', highlight);
      tbody.appendChild(tr);
    });

    table.appendChild(tbody);
    wrap.appendChild(table);
    manifest.appendChild(wrap);
  }

  grid.appendChild(manifest);
  grid.appendChild(createMapPanel({ title: 'Route Verification Map' }, ctx));
  root.appendChild(grid);
}

/**
 * Render the Georeferencing Accuracy view: verdict banner, bounded Monte Carlo
 * seed/trials re-run form, SVG Error CDF chart, and per-condition statistics table.
 *
 * @param {HTMLElement} root - View container element.
 * @param {{ state: Record<string, any>, render: (moveFocus: boolean) => void }} ctx - App state & re-render handle.
 * @returns {void}
 */
export function renderAccuracyView(root, ctx) {
  const { state, render } = ctx;
  const rep = state.evaluation;

  const topBar = el('section', {
    class: 'panel',
    'aria-label': 'Georeferencing accuracy verdict and re-run controls',
  });
  const th = el('div', { class: 'panel-header' });
  th.appendChild(el('h2', null, 'Monte Carlo Georeferencing Accuracy'));
  th.appendChild(badge('SIMULATED EVALUATION', 'badge-simulated'));
  topBar.appendChild(th);

  const tb = el('div', { class: 'panel-body' });
  if (rep && rep.verdict) {
    tb.appendChild(el('p', { class: 'mono' }, `Verdict: ${rep.verdict}`));
  } else if (rep && Array.isArray(rep.conditions)) {
    const passed = rep.conditions.filter(
      (c) => c.passed || c.meets_target || Number(c.mean_m) <= 10.0
    ).length;
    tb.appendChild(
      el(
        'p',
        { class: 'mono' },
        `Target <= 10.0 m mean positional error met in ${passed} of ${rep.conditions.length} simulated conditions.`
      )
    );
  } else {
    tb.appendChild(el('p', { class: 'muted' }, 'Evaluation report not loaded yet.'));
  }

  if (rep && rep.noise_model) {
    const nm = typeof rep.noise_model === 'string' ? rep.noise_model : JSON.stringify(rep.noise_model);
    tb.appendChild(el('p', { class: 'muted mono' }, `Noise model: ${nm}`));
  }

  // Bounded re-run seed and trial-count controls
  const form = el('form', { class: 'form-inline no-print' });
  const fSeed = el('div', { class: 'field' });
  fSeed.appendChild(el('label', { for: 'eval-seed' }, 'Seed'));
  const seedInput = el('input', {
    id: 'eval-seed',
    type: 'number',
    min: '0',
    max: '999999',
    value: String((rep && rep.seed) || 42),
  });
  fSeed.appendChild(seedInput);

  const fTrials = el('div', { class: 'field' });
  fTrials.appendChild(el('label', { for: 'eval-trials' }, 'Trials / cond'));
  const trialsInput = el('input', {
    id: 'eval-trials',
    type: 'number',
    min: '100',
    max: '2000',
    value: String((rep && rep.trials_per_condition) || 1000),
  });
  fTrials.appendChild(trialsInput);

  const runEvalBtn = el('button', { type: 'submit', class: 'btn' }, 'Re-run evaluation');
  form.appendChild(fSeed);
  form.appendChild(fTrials);
  form.appendChild(runEvalBtn);

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    runEvalBtn.disabled = true;
    announce('Re-running Monte Carlo georeferencing evaluation.');
    try {
      const nextRep = await rerunGeorefEvaluation({
        seed: Number(seedInput.value) || 42,
        trials: Number(trialsInput.value) || 1000,
      });
      state.evaluation = nextRep;
      announce('Updated georeferencing evaluation results.');
      render(false);
    } catch (err) {
      state.errorMessage = err.message;
      announce(`Evaluation error: ${err.message}`);
      render(false);
    } finally {
      runEvalBtn.disabled = false;
    }
  });

  tb.appendChild(form);
  topBar.appendChild(tb);
  root.appendChild(topBar);

  // SVG Error CDF Chart
  const cdfPanel = el('section', { class: 'panel', 'aria-label': 'Error CDF chart' });
  const ch = el('div', { class: 'panel-header' });
  ch.appendChild(el('h2', null, 'Positional Error CDF (10 m Target Line)'));
  ch.appendChild(el('span', { class: 'label-caps' }, 'Local ENU horizontal error'));
  cdfPanel.appendChild(ch);
  const cdfMount = el('div', { class: 'panel-body' });
  window.FloodlineCharts.renderErrorCdf(cdfMount, rep);
  cdfPanel.appendChild(cdfMount);
  root.appendChild(cdfPanel);

  // Full per-condition results table
  const conditions = (rep && (rep.conditions || rep.results)) || [];
  const tblPanel = el('section', {
    class: 'panel',
    'aria-label': 'Evaluation condition results table',
  });
  const tbh = el('div', { class: 'panel-header' });
  tbh.appendChild(el('h2', null, 'Per-Condition Error Statistics (Simulated)'));
  tblPanel.appendChild(tbh);

  if (conditions.length === 0) {
    const empty = el('div', { class: 'panel-body' });
    empty.appendChild(el('p', { class: 'muted' }, 'No condition rows available.'));
    tblPanel.appendChild(empty);
  } else {
    const wrap = el('div', { class: 'table-wrap' });
    const table = el('table', { class: 'data-table' });
    const thead = el('thead');
    const hr = el('tr');
    ['Altitude (m)', 'Off-Nadir (deg)', 'Mean (m)', 'Median (m)', 'P95 (m)', 'RMSE (m)', 'Target <= 10 m'].forEach(
      (h) => hr.appendChild(el('th', null, h))
    );
    thead.appendChild(hr);
    table.appendChild(thead);

    const tbody = el('tbody');
    conditions.forEach((c) => {
      const pass = c.passed !== undefined ? Boolean(c.passed) : Number(c.mean_m) <= 10.0;
      const tr = el('tr');
      tr.appendChild(el('td', { class: 'num' }, String(c.altitude_m ?? '--')));
      tr.appendChild(el('td', { class: 'num' }, String(c.off_nadir_deg ?? '--')));
      tr.appendChild(el('td', { class: 'num' }, formatNum(c.mean_m || 0, 2)));
      tr.appendChild(el('td', { class: 'num' }, formatNum(c.median_m || 0, 2)));
      tr.appendChild(el('td', { class: 'num' }, formatNum(c.p95_m || 0, 2)));
      tr.appendChild(el('td', { class: 'num' }, formatNum(c.rmse_m || 0, 2)));
      const pTd = el('td');
      pTd.appendChild(badge(pass ? 'PASS' : 'FAIL', pass ? 'badge-ok' : 'badge-warn'));
      tr.appendChild(pTd);
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    wrap.appendChild(table);
    tblPanel.appendChild(wrap);
  }
  root.appendChild(tblPanel);
}

/**
 * Render the Data & Exports view with per-run artifact download links and
 * the dataset provenance ledger.
 *
 * @param {HTMLElement} root - View container element.
 * @param {{ state: Record<string, any> }} ctx - App state context.
 * @returns {void}
 */
export function renderExportsView(root, ctx) {
  const { state } = ctx;
  const dlPanel = el('section', { class: 'panel', 'aria-label': 'Direct data exports' });
  const dh = el('div', { class: 'panel-header' });
  dh.appendChild(el('h2', null, 'Exportable Products & Schemas'));
  dlPanel.appendChild(dh);

  const db = el('div', { class: 'panel-body' });
  if (!state.runId) {
    db.appendChild(
      el(
        'p',
        { class: 'muted' },
        'Run the demo mission first to activate per-run GeoJSON, CSV, MP4, and WebVTT download links.'
      )
    );
  } else {
    const rid = encodeURIComponent(state.runId);
    const links = [
      { label: 'detections.geojson (RFC 7946)', href: `/api/v1/runs/${rid}/detections.geojson`, dl: `detections-${state.runId}.geojson` },
      { label: 'detections.csv (Tabular)', href: `/api/v1/runs/${rid}/detections.csv`, dl: `detections-${state.runId}.csv` },
      { label: 'video.mp4 (Annotated H.264)', href: `/api/v1/runs/${rid}/video.mp4`, dl: `uav-annotated-${state.runId}.mp4` },
      { label: 'captions.vtt (WebVTT track)', href: `/api/v1/runs/${rid}/captions.vtt`, dl: `captions-${state.runId}.vtt` },
      { label: 'OpenAPI / JSON Schemas (/docs)', href: '/docs', dl: null },
    ];
    const list = el('ul', { class: 'nav-list' });
    links.forEach((item) => {
      const li = el('li');
      const attrs = { class: 'btn', href: item.href };
      if (item.dl) attrs.download = item.dl;
      li.appendChild(el('a', attrs, item.label));
      list.appendChild(li);
    });
    db.appendChild(list);
  }
  dlPanel.appendChild(db);
  root.appendChild(dlPanel);

  // Dataset provenance ledger
  const provPanel = el('section', { class: 'panel', 'aria-label': 'Dataset provenance table' });
  const ph = el('div', { class: 'panel-header' });
  ph.appendChild(el('h2', null, 'Data Provenance Ledger'));
  provPanel.appendChild(ph);

  const rows = (state.mission && state.mission.datasets) || [
    { dataset: 'Before/After SAR Imagery', provenance: 'simulated', licence: 'CC0-1.0', notes: 'Synthetically generated C-band VV backscatter for Adyar sector' },
    { dataset: 'UAV Clip & Telemetry', provenance: 'simulated', licence: 'CC0-1.0', notes: 'Simulated flight path with known ground-control coordinates' },
    { dataset: 'Roads, Buildings, Facilities', provenance: 'simulated', licence: 'CC0-1.0', notes: 'Synthetic urban survey geometry with flood intersections' },
    { dataset: 'Response Units & Occupancy', provenance: 'simulated', licence: 'CC0-1.0', notes: 'Editable sample assumptions for planning demonstration' },
  ];

  const wrap = el('div', { class: 'table-wrap' });
  const table = el('table', { class: 'data-table' });
  const thead = el('thead');
  const hr = el('tr');
  ['Dataset', 'Provenance', 'Licence', 'Notes'].forEach((h) => hr.appendChild(el('th', null, h)));
  thead.appendChild(hr);
  table.appendChild(thead);

  const tbody = el('tbody');
  rows.forEach((r) => {
    const tr = el('tr');
    tr.appendChild(el('td', null, r.dataset || r.name || '--'));
    const pTd = el('td');
    const isReal = String(r.provenance || 'simulated').toLowerCase() === 'real';
    pTd.appendChild(badge(isReal ? 'REAL' : 'SIMULATED', isReal ? 'badge-real' : 'badge-simulated'));
    tr.appendChild(pTd);
    tr.appendChild(el('td', { class: 'mono' }, r.licence || r.license || '--'));
    tr.appendChild(el('td', null, r.notes || r.description || '--'));
    tbody.appendChild(tr);
  });
  table.appendChild(tbody);
  wrap.appendChild(table);
  provPanel.appendChild(wrap);
  root.appendChild(provPanel);
}

/**
 * Render the printable one-page Situation Report (SITREP) view.
 *
 * @param {HTMLElement} root - View container element.
 * @param {{ state: Record<string, any> }} ctx - App state context.
 * @returns {void}
 */
export function renderSitrepView(root, ctx) {
  const { state } = ctx;
  const sheet = el('article', { class: 'sitrep-sheet', 'aria-label': 'Printable situation report' });
  const top = el('div', { class: 'view-header' });
  top.appendChild(el('h2', null, 'Floodline Situation Report (One-Page Ledger)'));
  const printBtn = el('button', { type: 'button', class: 'btn btn-primary no-print' }, 'Print SITREP');
  printBtn.addEventListener('click', () => window.print());
  top.appendChild(printBtn);
  sheet.appendChild(top);

  const m = state.mission || {};
  const counts = computeSummaryCounts(state);
  const meta = el('div', { class: 'sitrep-meta-grid mono' });
  meta.appendChild(el('div', null, `Mission: ${m.mission_id || 'DEMO-ADYAR'}`));
  meta.appendChild(el('div', null, `Sector: ${m.area_name || 'Adyar South Survey Sector'}`));
  meta.appendChild(el('div', null, `Run ID: ${state.runId || 'Not run'}`));
  meta.appendChild(el('div', null, `Provenance: ${String(m.provenance || 'SIMULATED').toUpperCase()}`));
  meta.appendChild(el('div', null, `Detections: ${counts.totalDets} merged`));
  meta.appendChild(el('div', null, `Blocked roads: ${counts.blockedRoads} / ${counts.totalRoads}`));
  sheet.appendChild(meta);

  sheet.appendChild(el('h3', null, 'Top Priority Zones'));
  if (state.zones.length === 0) {
    sheet.appendChild(
      el('p', { class: 'muted' }, 'No priority zones computed yet. Run the demo mission to populate SITREP tables.')
    );
  } else {
    const zTable = el('table', { class: 'data-table' });
    const zh = el('thead');
    const zhr = el('tr');
    ['Rank', 'Zone', 'Score', 'Exposed Est.', 'Access'].forEach((h) => zhr.appendChild(el('th', null, h)));
    zh.appendChild(zhr);
    zTable.appendChild(zh);
    const zb = el('tbody');
    state.zones.slice(0, 5).forEach((z, idx) => {
      const tr = el('tr');
      tr.appendChild(el('td', { class: 'num' }, `#${z.rank || idx + 1}`));
      tr.appendChild(el('td', { class: 'mono' }, z.zone_id || z.id || '--'));
      tr.appendChild(el('td', { class: 'num' }, formatNum(z.score || 0, 2)));
      tr.appendChild(el('td', { class: 'num' }, String(z.exposed_people_est ?? z.estimated_population ?? 0)));
      tr.appendChild(el('td', null, z.isolated || z.cut_off ? 'Cut off (Boat/Air)' : 'Road accessible'));
      zb.appendChild(tr);
    });
    zTable.appendChild(zb);
    sheet.appendChild(zTable);
  }

  sheet.appendChild(el('h3', null, 'Resource Assignments'));
  const assignments = (state.plan && state.plan.assignments) || [];
  if (assignments.length === 0) {
    sheet.appendChild(el('p', { class: 'muted' }, 'No assignments available.'));
  } else {
    const pTable = el('table', { class: 'data-table' });
    const ph = el('thead');
    const phr = el('tr');
    ['Unit', 'Mobility', 'Target Zone', 'ETA (min)', 'Rationale'].forEach((h) => phr.appendChild(el('th', null, h)));
    ph.appendChild(phr);
    pTable.appendChild(ph);
    const pb = el('tbody');
    assignments.forEach((a) => {
      const tr = el('tr');
      tr.appendChild(el('td', { class: 'mono' }, a.unit_id || '--'));
      tr.appendChild(el('td', { class: 'mono' }, a.mobility || '--'));
      tr.appendChild(el('td', { class: 'mono' }, a.zone_id || '--'));
      tr.appendChild(el('td', { class: 'num' }, formatNum(a.eta_min, 1)));
      tr.appendChild(el('td', null, a.rationale || '--'));
      pb.appendChild(tr);
    });
    pTable.appendChild(pb);
    sheet.appendChild(pTable);
  }

  sheet.appendChild(
    el(
      'p',
      { class: 'muted mono' },
      'Notice: Flood-overlap severity represents inundation exposure, not structural engineering inspection. Simulated demo inputs are labelled SIMULATED.'
    )
  );
  root.appendChild(sheet);
}
