/**
 * Floodline Field-Operations Console Application (app.js)
 * Hash-routed, strict-CSP, XSS-safe (zero innerHTML, zero inline style attributes).
 * Connects to /api/v1/* for mission metadata, pipeline runs, layers, detections,
 * priority zones, response plans, agent traces, video/captions, and georef evaluation.
 */
(function () {
  'use strict';

  const ROUTES = {
    console: { title: 'Console — Floodline', heading: 'Field Operations Console' },
    video: { title: 'Video — Floodline', heading: 'Annotated UAV Video and Detections' },
    ledger: { title: 'Agent Ledger — Floodline', heading: 'Agent Execution Ledger' },
    plan: { title: 'Resource Plan — Floodline', heading: 'Resource Deployment Manifest' },
    accuracy: { title: 'Georeferencing Accuracy — Floodline', heading: 'Georeferencing Accuracy Evaluation' },
    exports: { title: 'Data and Exports — Floodline', heading: 'Data Products and Provenance' },
    sitrep: { title: 'SITREP — Floodline', heading: 'Situation Report (SITREP)' },
  };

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

  function el(tag, attrs, text) {
    const node = document.createElement(tag);
    if (attrs) {
      for (const [k, v] of Object.entries(attrs)) {
        if (v !== undefined && v !== null) node.setAttribute(k, String(v));
      }
    }
    if (text !== undefined && text !== null) {
      node.textContent = String(text);
    }
    return node;
  }

  function announce(msg) {
    const live = document.getElementById('sr-announcer');
    if (live) {
      live.textContent = '';
      window.setTimeout(() => {
        live.textContent = msg;
      }, 20);
    }
  }

  function setStatus(label) {
    const badge = document.getElementById('meta-status');
    if (badge) badge.textContent = String(label).toUpperCase();
  }

  async function apiJson(url, options) {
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

  function getRouteFromLocation() {
    if (window.location.pathname === '/sitrep') return 'sitrep';
    const raw = (window.location.hash || '#console').replace(/^#\/?/, '').toLowerCase();
    return ROUTES[raw] ? raw : 'console';
  }

  function updateNavHighlight() {
    const links = document.querySelectorAll('#primary-nav a[data-route]');
    links.forEach((a) => {
      if (a.getAttribute('data-route') === state.route) {
        a.setAttribute('aria-current', 'page');
      } else {
        a.removeAttribute('aria-current');
      }
    });
  }

  function initTheme() {
    const btn = document.getElementById('btn-theme-toggle');
    let saved = null;
    try {
      saved = window.localStorage.getItem('floodline-theme');
    } catch (_err) {
      saved = null;
    }
    if (saved === 'dark' || saved === 'light') {
      document.documentElement.setAttribute('data-theme', saved);
    }
    const syncLabel = () => {
      const current = document.documentElement.getAttribute('data-theme');
      const prefersDark =
        window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
      const isDark = current === 'dark' || (!current && prefersDark);
      if (btn) {
        btn.textContent = isDark ? 'Survey paper' : 'Night ops';
        btn.setAttribute('aria-pressed', String(isDark));
      }
    };
    syncLabel();
    if (btn) {
      btn.addEventListener('click', () => {
        const current = document.documentElement.getAttribute('data-theme');
        const prefersDark =
          window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
        const isDark = current === 'dark' || (!current && prefersDark);
        const next = isDark ? 'light' : 'dark';
        document.documentElement.setAttribute('data-theme', next);
        try {
          window.localStorage.setItem('floodline-theme', next);
        } catch (_err) {
          // Ignore storage restrictions
        }
        syncLabel();
        announce(`Switched display theme to ${next === 'dark' ? 'night ops' : 'survey paper'}.`);
      });
    }
  }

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
      const be = m.detector_backend || m.backend || 'reference';
      backendEl.textContent = `DETECTOR: ${String(be).toUpperCase()}`;
    }
  }

  async function loadMissionAndEval() {
    try {
      const [mission, evaluation] = await Promise.all([
        apiJson('/api/v1/mission').catch(() => null),
        apiJson('/api/v1/evaluation/georef').catch(() => null),
      ]);
      if (mission) {
        state.mission = mission;
        updateMissionStrip();
      }
      if (evaluation) {
        state.evaluation = evaluation;
      }
      renderCurrentView(false);
    } catch (err) {
      state.errorMessage = err.message;
      renderCurrentView(false);
    }
  }

  async function runDemoMission() {
    const runBtn = document.getElementById('btn-run-demo');
    if (runBtn) runBtn.disabled = true;
    state.errorMessage = null;
    state.runStatus = 'running';
    setStatus('RUNNING');
    announce('Starting demo mission pipeline.');

    try {
      const start = await apiJson('/api/v1/runs', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({}),
      });
      state.runId = start.run_id || start.id;
      let status = String(start.status || 'running').toLowerCase();

      let attempts = 0;
      while (!['completed', 'ready', 'succeeded', 'done', 'failed'].includes(status) && attempts < 90) {
        await new Promise((r) => window.setTimeout(r, 500));
        const poll = await apiJson(`/api/v1/runs/${encodeURIComponent(state.runId)}`);
        status = String(poll.status || 'running').toLowerCase();
        state.runProgress = poll.stages || poll.progress || null;
        setStatus(poll.current_stage ? `RUN: ${poll.current_stage}` : status);
        attempts += 1;
      }

      if (status === 'failed') {
        throw new Error('Mission pipeline failed during execution.');
      }

      const rid = encodeURIComponent(state.runId);
      const [layers, detections, zonesRes, plan, traceRes] = await Promise.all([
        apiJson(`/api/v1/runs/${rid}/layers`).catch(() => ({})),
        apiJson(`/api/v1/runs/${rid}/detections.geojson`).catch(() => ({ type: 'FeatureCollection', features: [] })),
        apiJson(`/api/v1/runs/${rid}/zones`).catch(() => ({ zones: [] })),
        apiJson(`/api/v1/runs/${rid}/plan`).catch(() => ({ assignments: [] })),
        apiJson(`/api/v1/runs/${rid}/trace`).catch(() => ({ entries: [] })),
      ]);

      state.layers = layers;
      state.detections = detections;
      state.zones = Array.isArray(zonesRes) ? zonesRes : zonesRes.zones || [];
      state.plan = plan;
      state.trace = Array.isArray(traceRes) ? traceRes : traceRes.entries || traceRes.trace || traceRes.agents || [];
      state.runStatus = 'ready';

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

  function computeSummaryCounts() {
    const dets = (state.detections && state.detections.features) || [];
    const byClass = { person: 0, vehicle: 0, building: 0 };
    for (const f of dets) {
      const c = String((f.properties && (f.properties.class || f.properties.object_class)) || '').toLowerCase();
      if (c in byClass) byClass[c] += 1;
    }
    const bldgs = (state.layers && state.layers.buildings && state.layers.buildings.features) || [];
    const sev = { none: 0, minor: 0, major: 0, inundated: 0 };
    for (const f of bldgs) {
      const s = String((f.properties && (f.properties.severity || f.properties.inundation_severity)) || 'none').toLowerCase();
      if (s in sev) sev[s] += 1;
    }
    const roads = (state.layers && state.layers.roads && state.layers.roads.features) || [];
    let blockedRoads = 0;
    for (const f of roads) {
      const p = f.properties || {};
      if (p.blocked || p.is_blocked || p.status === 'blocked') blockedRoads += 1;
    }
    const cutoffZones = state.zones.filter((z) => z.isolated || z.cut_off || z.road_accessible === false).length;
    return { totalDets: dets.length, byClass, sev, totalRoads: roads.length, blockedRoads, cutoffZones };
  }

  function createMapPanel(options) {
    const panel = el('section', { class: 'panel', 'aria-label': options.title || 'Vector map' });
    const header = el('div', { class: 'panel-header' });
    header.appendChild(el('h2', null, options.title || 'Tactical Sector Map'));

    const toolbar = el('div', { class: 'map-toolbar' });
    const btnIn = el('button', { type: 'button', class: 'btn btn-compact', 'aria-label': 'Zoom in map' }, '+');
    const btnOut = el('button', { type: 'button', class: 'btn btn-compact', 'aria-label': 'Zoom out map' }, '-');
    const btnReset = el('button', { type: 'button', class: 'btn btn-compact' }, 'Reset');
    toolbar.appendChild(btnIn);
    toolbar.appendChild(btnOut);
    toolbar.appendChild(btnReset);
    header.appendChild(toolbar);
    panel.appendChild(header);

    const mount = el('div');
    panel.appendChild(mount);

    const map = new window.FloodlineMap.VectorMap(mount, {
      mini: Boolean(options.mini),
      height: options.mini ? 300 : 480,
      ariaLabel: options.title || 'Floodline vector map',
      onSelectZone: (zoneId) => {
        state.selectedZoneId = zoneId;
        announce(`Selected priority zone ${zoneId}.`);
        renderCurrentView(false);
      },
      onSelectDetection: (detId, props) => {
        state.selectedDetectionId = detId;
        announce(`Selected detection ${detId}.`);
        if (state.activeVideoEl && props && typeof props.video_time_s === 'number') {
          state.activeVideoEl.currentTime = props.video_time_s;
        }
        renderCurrentView(false);
      },
    });

    map.setData({
      layers: state.layers || {},
      detections: state.detections,
      zones: state.zones,
      plan: state.plan,
      visibility: state.visibility,
      selectedZoneId: state.selectedZoneId,
      selectedDetectionId: state.selectedDetectionId,
      selectedAssignmentId: state.selectedAssignmentId,
    });

    btnIn.addEventListener('click', () => map.setZoom(map.zoom * 1.25));
    btnOut.addEventListener('click', () => map.setZoom(map.zoom * 0.8));
    btnReset.addEventListener('click', () => map.resetView());

    state.activeMap = map;
    return panel;
  }

  function renderConsoleView(root) {
    const counts = computeSummaryCounts();
    const kpi = el('section', { class: 'kpi-strip', 'aria-label': 'Mission summary counts' });

    const c1 = el('div', { class: 'kpi-cell' });
    c1.appendChild(el('div', { class: 'label-caps' }, 'Merged Detections'));
    c1.appendChild(el('div', { class: 'kpi-value' }, String(counts.totalDets)));
    c1.appendChild(el('div', { class: 'kpi-sub mono' }, `P:${counts.byClass.person} V:${counts.byClass.vehicle} B:${counts.byClass.building}`));
    kpi.appendChild(c1);

    const c2 = el('div', { class: 'kpi-cell' });
    c2.appendChild(el('div', { class: 'label-caps' }, 'Inundation Exposure'));
    c2.appendChild(el('div', { class: 'kpi-value' }, String(counts.sev.minor + counts.sev.major + counts.sev.inundated)));
    c2.appendChild(el('div', { class: 'kpi-sub mono' }, `Inund:${counts.sev.inundated} Maj:${counts.sev.major} Min:${counts.sev.minor}`));
    kpi.appendChild(c2);

    const c3 = el('div', { class: 'kpi-cell' });
    c3.appendChild(el('div', { class: 'label-caps' }, 'Blocked Roads'));
    c3.appendChild(el('div', { class: 'kpi-value' }, `${counts.blockedRoads} / ${counts.totalRoads}`));
    c3.appendChild(el('div', { class: 'kpi-sub' }, 'Flood-fraction cutoff'));
    kpi.appendChild(c3);

    const c4 = el('div', { class: 'kpi-cell' });
    c4.appendChild(el('div', { class: 'label-caps' }, 'Cut-Off Clusters'));
    c4.appendChild(el('div', { class: 'kpi-value' }, String(counts.cutoffZones)));
    c4.appendChild(el('div', { class: 'kpi-sub' }, 'Boat or air required'));
    kpi.appendChild(c4);

    root.appendChild(kpi);

    if (!state.runId) {
      const notice = el('div', { class: 'status-notice' }, 'No active run yet. Select "Run demo mission" in the mission strip to execute the full assessment pipeline.');
      root.appendChild(notice);
    }

    const grid = el('div', { class: 'console-grid' });
    grid.appendChild(createMapPanel({ title: 'Sector Vector Map' }));

    // Right column: Priority Zones + Score Contributions
    const zonePanel = el('section', { class: 'panel', 'aria-label': 'Priority zones' });
    const zHeader = el('div', { class: 'panel-header' });
    zHeader.appendChild(el('h2', null, 'Priority Zones'));
    zHeader.appendChild(el('span', { class: 'label-caps' }, 'J / K to cycle'));
    zonePanel.appendChild(zHeader);

    if (state.zones.length === 0) {
      const body = el('div', { class: 'panel-body' });
      body.appendChild(el('p', { class: 'muted' }, 'No priority zones computed yet. Run the demo mission to rank flood clusters.'));
      zonePanel.appendChild(body);
    } else {
      const ul = el('ul', { class: 'zone-list' });
      let selectedZone = null;
      state.zones.forEach((z, idx) => {
        const zid = z.zone_id || z.id || `Z${idx + 1}`;
        const active = state.selectedZoneId === zid;
        if (active) selectedZone = z;

        const li = el('li', { class: 'zone-item' });
        const btn = el('button', {
          type: 'button',
          class: 'zone-button',
          'aria-pressed': String(active),
        });
        const top = el('div', { class: 'zone-row-top' });
        top.appendChild(el('span', { class: 'zone-rank' }, `#${z.rank || idx + 1} ${zid}`));
        top.appendChild(el('span', { class: 'zone-score' }, `Score ${Number(z.score || 0).toFixed(2)}`));
        btn.appendChild(top);

        const meta = el('div', { class: 'muted mono' });
        const pop = z.exposed_people_est ?? z.estimated_population ?? 0;
        const access = z.isolated || z.cut_off || z.road_accessible === false ? 'CUT OFF (Boat/Air)' : 'Road accessible';
        meta.textContent = `Est. exposed: ${pop} | ${access}`;
        btn.appendChild(meta);

        btn.addEventListener('click', () => {
          state.selectedZoneId = zid;
          announce(`Selected priority zone ${zid}.`);
          renderCurrentView(false);
        });
        li.appendChild(btn);
        ul.appendChild(li);
      });
      zonePanel.appendChild(ul);

      const detailZone = selectedZone || state.zones[0];
      if (detailZone) {
        const detBox = el('div', { class: 'zone-detail' });
        detBox.appendChild(el('h3', null, `Score Contributions — ${detailZone.zone_id || detailZone.id}`));
        const chartMount = el('div');
        window.FloodlineCharts.renderScoreBars(chartMount, detailZone.contributions || detailZone.factor_contributions || {});
        detBox.appendChild(chartMount);

        if (detailZone.rationale || detailZone.why) {
          detBox.appendChild(el('p', null, detailZone.rationale || detailZone.why));
        }
        if (detailZone.sensitivity_note || detailZone.sensitivity) {
          const sens = el('p', { class: 'muted mono' }, `Sensitivity: ${detailZone.sensitivity_note || detailZone.sensitivity}`);
          detBox.appendChild(sens);
        }
        zonePanel.appendChild(detBox);
      }
    }
    grid.appendChild(zonePanel);
    root.appendChild(grid);

    // Bottom: Synced Detection Timeline
    const tlPanel = el('section', { class: 'panel', 'aria-label': 'UAV detection timeline' });
    const tlHeader = el('div', { class: 'panel-header' });
    tlHeader.appendChild(el('h2', null, 'Detection Timeline'));
    tlHeader.appendChild(el('span', { class: 'label-caps' }, 'Select timestamp to inspect detection'));
    tlPanel.appendChild(tlHeader);

    const tlBody = el('div', { class: 'panel-body timeline-bar' });
    const features = (state.detections && state.detections.features) || [];
    if (features.length === 0) {
      tlBody.appendChild(el('p', { class: 'muted' }, 'No detections in this frame range.'));
    } else {
      const track = el('div', { class: 'timeline-track' });
      const sorted = features.slice().sort((a, b) => Number((a.properties && a.properties.video_time_s) || 0) - Number((b.properties && b.properties.video_time_s) || 0));
      sorted.slice(0, 32).forEach((f) => {
        const p = f.properties || {};
        const detId = p.id || p.track_id;
        const t = Number(p.video_time_s || 0);
        const tick = el(
          'button',
          {
            type: 'button',
            class: detId === state.selectedDetectionId ? 'timeline-tick timeline-tick-active' : 'timeline-tick',
          },
          `${t.toFixed(1)}s · ${p.class || 'obj'}`
        );
        tick.addEventListener('click', () => {
          state.selectedDetectionId = detId;
          announce(`Selected ${p.class || 'detection'} at ${t.toFixed(1)} seconds.`);
          renderCurrentView(false);
        });
        track.appendChild(tick);
      });
      tlBody.appendChild(track);
    }
    tlPanel.appendChild(tlBody);
    root.appendChild(tlPanel);
  }

  function renderVideoView(root) {
    if (!state.runId) {
      root.appendChild(el('div', { class: 'status-notice' }, 'Run the demo mission to generate the annotated UAV video, WebVTT captions, and synced detections.'));
      return;
    }

    const rid = encodeURIComponent(state.runId);
    const grid = el('div', { class: 'video-grid' });

    // Left: Native Video Player with Captions Track
    const vidPanel = el('section', { class: 'panel', 'aria-label': 'Annotated UAV video player' });
    const vHeader = el('div', { class: 'panel-header' });
    vHeader.appendChild(el('h2', null, 'Annotated UAV Feed'));
    vHeader.appendChild(el('span', { class: 'badge badge-simulated' }, 'SIMULATED UAV'));
    vidPanel.appendChild(vHeader);

    const video = el('video', {
      class: 'video-player',
      controls: '',
      preload: 'metadata',
      src: `/api/v1/runs/${rid}/video.mp4`,
    });
    const track = el('track', {
      kind: 'captions',
      src: `/api/v1/runs/${rid}/captions.vtt`,
      srclang: 'en',
      label: 'Detection descriptions',
      default: '',
    });
    video.appendChild(track);
    vidPanel.appendChild(video);

    const vFoot = el('div', { class: 'panel-body' });
    vFoot.appendChild(el('p', { class: 'muted' }, 'Controls: Space play/pause, [ and ] scrub 2 seconds. Clicking any detection row seeks the video and highlights its georeferenced marker.'));
    vidPanel.appendChild(vFoot);
    grid.appendChild(vidPanel);
    state.activeVideoEl = video;

    // Right: Mini-map synced with video
    grid.appendChild(createMapPanel({ title: 'Synced Location Mini-Map', mini: true }));
    root.appendChild(grid);

    // Live Detection Table
    const detPanel = el('section', { class: 'panel', 'aria-label': 'Georeferenced detections table' });
    const dHeader = el('div', { class: 'panel-header' });
    dHeader.appendChild(el('h2', null, 'Georeferenced Detections'));
    dHeader.appendChild(el('span', { class: 'label-caps' }, 'Click row to seek video'));
    detPanel.appendChild(dHeader);

    const features = (state.detections && state.detections.features) || [];
    if (features.length === 0) {
      const empty = el('div', { class: 'panel-body' });
      empty.appendChild(el('p', { class: 'muted' }, 'No detections recorded for this run.'));
      detPanel.appendChild(empty);
    } else {
      const wrap = el('div', { class: 'table-wrap' });
      const table = el('table', { class: 'data-table' });
      const thead = el('thead');
      const hr = el('tr');
      ['ID', 'Class', 'Conf', 'Time (s)', 'Location (WGS84)', 'Zone', 'Backend'].forEach((h) => hr.appendChild(el('th', null, h)));
      thead.appendChild(hr);
      table.appendChild(thead);

      const tbody = el('tbody');
      const rowRefs = [];
      features.forEach((f) => {
        const p = f.properties || {};
        const coords = (f.geometry && f.geometry.coordinates) || [0, 0];
        const detId = p.id || p.track_id || '--';
        const t = Number(p.video_time_s || 0);
        const tr = el('tr', {
          class: detId === state.selectedDetectionId ? 'row-clickable row-selected' : 'row-clickable',
          tabindex: '0',
          'aria-selected': String(detId === state.selectedDetectionId),
        });
        tr.appendChild(el('td', { class: 'mono' }, detId));
        tr.appendChild(el('td', null, p.class || p.object_class || '--'));
        tr.appendChild(el('td', { class: 'num' }, Number(p.confidence || 0).toFixed(2)));
        tr.appendChild(el('td', { class: 'num' }, t.toFixed(1)));
        tr.appendChild(el('td', { class: 'mono' }, `${Number(coords[1]).toFixed(5)}N, ${Number(coords[0]).toFixed(5)}E`));
        tr.appendChild(el('td', { class: 'mono' }, p.zone_id || '--'));
        tr.appendChild(el('td', { class: 'mono' }, p.backend || '--'));

        const selectRow = () => {
          state.selectedDetectionId = detId;
          video.currentTime = t;
          if (state.activeMap) {
            state.activeMap.setData({ selectedDetectionId: detId });
          }
          rowRefs.forEach((r) => {
            const isSel = r.detId === detId;
            r.tr.className = isSel ? 'row-clickable row-selected' : 'row-clickable';
            r.tr.setAttribute('aria-selected', String(isSel));
          });
          announce(`Seeked video to ${t.toFixed(1)} seconds for ${p.class || 'detection'} ${detId}.`);
        };

        tr.addEventListener('click', selectRow);
        tr.addEventListener('keydown', (e) => {
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault();
            selectRow();
          }
        });
        rowRefs.push({ detId, t, tr });
        tbody.appendChild(tr);
      });

      video.addEventListener('timeupdate', () => {
        const ct = video.currentTime;
        let closest = null;
        let bestDiff = Infinity;
        for (const r of rowRefs) {
          const diff = Math.abs(r.t - ct);
          if (diff < bestDiff && diff <= 1.5) {
            bestDiff = diff;
            closest = r;
          }
        }
        if (closest && closest.detId !== state.selectedDetectionId) {
          state.selectedDetectionId = closest.detId;
          rowRefs.forEach((r) => {
            const isSel = r.detId === closest.detId;
            r.tr.className = isSel ? 'row-clickable row-selected' : 'row-clickable';
            r.tr.setAttribute('aria-selected', String(isSel));
          });
          if (state.activeMap) {
            state.activeMap.setData({ selectedDetectionId: closest.detId });
          }
        }
      });

      table.appendChild(tbody);
      wrap.appendChild(table);
      detPanel.appendChild(wrap);
    }
    root.appendChild(detPanel);
  }

  function renderLedgerView(root) {
    const panel = el('section', { class: 'panel', 'aria-label': 'Agent execution ledger' });
    const header = el('div', { class: 'panel-header' });
    header.appendChild(el('h2', null, 'Six-Agent Pipeline Trace'));
    header.appendChild(el('span', { class: 'label-caps' }, 'Deterministic core + Gemini interpretation + Verifier'));
    panel.appendChild(header);

    if (state.trace.length === 0) {
      const body = el('div', { class: 'panel-body' });
      body.appendChild(el('p', { class: 'muted' }, 'No agent trace recorded yet. Run the demo mission to inspect all six specialised agents.'));
      panel.appendChild(body);
      root.appendChild(panel);
      return;
    }

    const wrap = el('div', { class: 'table-wrap' });
    const table = el('table', { class: 'data-table' });
    const thead = el('thead');
    const hr = el('tr');
    ['Agent', 'Mode / Source', 'Tools Used', 'Duration', 'Status', 'Verifier Check', 'I/O Summary'].forEach((h) => hr.appendChild(el('th', null, h)));
    thead.appendChild(hr);
    table.appendChild(thead);

    const tbody = el('tbody');
    state.trace.forEach((entry) => {
      const tr = el('tr');
      tr.appendChild(el('td', { class: 'mono' }, entry.agent_name || entry.agent || entry.name || '--'));

      const modeCell = el('td');
      const modeRaw = String(entry.mode || entry.rationale_source || (entry.used_gemini ? 'Gemini' : 'template')).trim();
      const isGemini = modeRaw.toLowerCase().includes('gemini');
      modeCell.appendChild(el('span', { class: isGemini ? 'badge badge-ok' : 'badge' }, isGemini ? 'Gemini' : modeRaw));
      tr.appendChild(modeCell);

      const tools = Array.isArray(entry.tools_used || entry.tools) ? (entry.tools_used || entry.tools).join(', ') : String(entry.tools || '--');
      tr.appendChild(el('td', { class: 'mono' }, tools || '--'));

      const durMs = entry.duration_ms ?? (typeof entry.duration_s === 'number' ? entry.duration_s * 1000 : null);
      tr.appendChild(el('td', { class: 'num' }, durMs !== null ? `${Math.round(durMs)} ms` : '--'));

      const st = String(entry.status || 'ok');
      const stCell = el('td');
      stCell.appendChild(el('span', { class: st === 'ok' || st === 'passed' || st === 'completed' ? 'badge badge-ok' : 'badge badge-warn' }, st));
      tr.appendChild(stCell);

      const ver = entry.verifier_result || entry.verifier_check || (entry.verified === true ? 'PASS' : entry.verified === false ? 'FAIL' : '--');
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

  function renderPlanView(root) {
    const assignments = (state.plan && state.plan.assignments) || [];
    const grid = el('div', { class: 'split-grid' });

    const manifest = el('section', { class: 'panel', 'aria-label': 'Resource deployment manifest' });
    const header = el('div', { class: 'panel-header' });
    header.appendChild(el('h2', null, 'Deployment Manifest'));
    header.appendChild(el('span', { class: 'badge badge-simulated' }, 'SAMPLE UNITS'));
    manifest.appendChild(header);

    if (assignments.length === 0) {
      const body = el('div', { class: 'panel-body' });
      body.appendChild(el('p', { class: 'muted' }, 'No resource assignments generated yet. Run the demo mission to compute optimal unit routing.'));
      manifest.appendChild(body);
    } else {
      const wrap = el('div', { class: 'table-wrap' });
      const table = el('table', { class: 'data-table' });
      const thead = el('thead');
      const hr = el('tr');
      ['Unit', 'Mobility', 'Depot -> Zone', 'Route (m)', 'ETA (min)', 'Cap', 'Rationale', 'Constraints'].forEach((h) => hr.appendChild(el('th', null, h)));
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
        tr.appendChild(el('td', { class: 'num' }, a.route_length_m !== undefined ? Math.round(Number(a.route_length_m)) : '--'));
        tr.appendChild(el('td', { class: 'num' }, a.eta_min !== undefined ? Number(a.eta_min).toFixed(1) : '--'));
        tr.appendChild(el('td', { class: 'num' }, a.capacity !== undefined ? String(a.capacity) : '--'));

        const ratTd = el('td');
        ratTd.appendChild(el('div', null, a.rationale || '--'));
        if (a.rationale_source) {
          ratTd.appendChild(el('span', { class: 'badge' }, a.rationale_source));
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
    grid.appendChild(createMapPanel({ title: 'Route Verification Map' }));
    root.appendChild(grid);
  }

  function renderAccuracyView(root) {
    const rep = state.evaluation;

    const topBar = el('section', { class: 'panel', 'aria-label': 'Georeferencing accuracy verdict and re-run controls' });
    const th = el('div', { class: 'panel-header' });
    th.appendChild(el('h2', null, 'Monte Carlo Georeferencing Accuracy'));
    th.appendChild(el('span', { class: 'badge badge-simulated' }, 'SIMULATED EVALUATION'));
    topBar.appendChild(th);

    const tb = el('div', { class: 'panel-body' });
    if (rep && rep.verdict) {
      tb.appendChild(el('p', { class: 'mono' }, `Verdict: ${rep.verdict}`));
    } else if (rep && Array.isArray(rep.conditions)) {
      const passed = rep.conditions.filter((c) => c.passed || c.meets_target || Number(c.mean_m) <= 10.0).length;
      tb.appendChild(el('p', { class: 'mono' }, `Target <= 10.0 m mean positional error met in ${passed} of ${rep.conditions.length} simulated conditions.`));
    } else {
      tb.appendChild(el('p', { class: 'muted' }, 'Evaluation report not loaded yet.'));
    }

    if (rep && rep.noise_model) {
      const nm = typeof rep.noise_model === 'string' ? rep.noise_model : JSON.stringify(rep.noise_model);
      tb.appendChild(el('p', { class: 'muted mono' }, `Noise model: ${nm}`));
    }

    // Bounded re-run seed control
    const form = el('form', { class: 'form-inline no-print' });
    const fSeed = el('div', { class: 'field' });
    fSeed.appendChild(el('label', { for: 'eval-seed' }, 'Seed'));
    const seedInput = el('input', { id: 'eval-seed', type: 'number', min: '0', max: '999999', value: String((rep && rep.seed) || 42) });
    fSeed.appendChild(seedInput);

    const fTrials = el('div', { class: 'field' });
    fTrials.appendChild(el('label', { for: 'eval-trials' }, 'Trials / cond'));
    const trialsInput = el('input', { id: 'eval-trials', type: 'number', min: '100', max: '2000', value: String((rep && rep.trials_per_condition) || 1000) });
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
        const nextRep = await apiJson('/api/v1/evaluation/georef', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            seed: Number(seedInput.value) || 42,
            trials: Math.min(2000, Math.max(100, Number(trialsInput.value) || 1000)),
          }),
        });
        state.evaluation = nextRep;
        announce('Updated georeferencing evaluation results.');
        renderCurrentView(false);
      } catch (err) {
        state.errorMessage = err.message;
        announce(`Evaluation error: ${err.message}`);
        renderCurrentView(false);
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

    // Full condition results table
    const conditions = (rep && (rep.conditions || rep.results)) || [];
    const tblPanel = el('section', { class: 'panel', 'aria-label': 'Evaluation condition results table' });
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
      ['Altitude (m)', 'Off-Nadir (deg)', 'Mean (m)', 'Median (m)', 'P95 (m)', 'RMSE (m)', 'Target <= 10 m'].forEach((h) => hr.appendChild(el('th', null, h)));
      thead.appendChild(hr);
      table.appendChild(thead);

      const tbody = el('tbody');
      conditions.forEach((c) => {
        const pass = c.passed !== undefined ? Boolean(c.passed) : Number(c.mean_m) <= 10.0;
        const tr = el('tr');
        tr.appendChild(el('td', { class: 'num' }, String(c.altitude_m ?? '--')));
        tr.appendChild(el('td', { class: 'num' }, String(c.off_nadir_deg ?? '--')));
        tr.appendChild(el('td', { class: 'num' }, Number(c.mean_m || 0).toFixed(2)));
        tr.appendChild(el('td', { class: 'num' }, Number(c.median_m || 0).toFixed(2)));
        tr.appendChild(el('td', { class: 'num' }, Number(c.p95_m || 0).toFixed(2)));
        tr.appendChild(el('td', { class: 'num' }, Number(c.rmse_m || 0).toFixed(2)));
        const pTd = el('td');
        pTd.appendChild(el('span', { class: pass ? 'badge badge-ok' : 'badge badge-warn' }, pass ? 'PASS' : 'FAIL'));
        tr.appendChild(pTd);
        tbody.appendChild(tr);
      });
      table.appendChild(tbody);
      wrap.appendChild(table);
      tblPanel.appendChild(wrap);
    }
    root.appendChild(tblPanel);
  }

  function renderExportsView(root) {
    const dlPanel = el('section', { class: 'panel', 'aria-label': 'Direct data exports' });
    const dh = el('div', { class: 'panel-header' });
    dh.appendChild(el('h2', null, 'Exportable Products & Schemas'));
    dlPanel.appendChild(dh);

    const db = el('div', { class: 'panel-body' });
    if (!state.runId) {
      db.appendChild(el('p', { class: 'muted' }, 'Run the demo mission first to activate per-run GeoJSON, CSV, MP4, and WebVTT download links.'));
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

    // Provenance table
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
      pTd.appendChild(el('span', { class: isReal ? 'badge badge-real' : 'badge badge-simulated' }, isReal ? 'REAL' : 'SIMULATED'));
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

  function renderSitrepView(root) {
    const sheet = el('article', { class: 'sitrep-sheet', 'aria-label': 'Printable situation report' });
    const top = el('div', { class: 'view-header' });
    top.appendChild(el('h2', null, 'Floodline Situation Report (One-Page Ledger)'));
    const printBtn = el('button', { type: 'button', class: 'btn btn-primary no-print' }, 'Print SITREP');
    printBtn.addEventListener('click', () => window.print());
    top.appendChild(printBtn);
    sheet.appendChild(top);

    const m = state.mission || {};
    const counts = computeSummaryCounts();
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
      sheet.appendChild(el('p', { class: 'muted' }, 'No priority zones computed yet. Run the demo mission to populate SITREP tables.'));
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
        tr.appendChild(el('td', { class: 'num' }, Number(z.score || 0).toFixed(2)));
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
        tr.appendChild(el('td', { class: 'num' }, a.eta_min !== undefined ? Number(a.eta_min).toFixed(1) : '--'));
        tr.appendChild(el('td', null, a.rationale || '--'));
        pb.appendChild(tr);
      });
      pTable.appendChild(pb);
      sheet.appendChild(pTable);
    }

    sheet.appendChild(el('p', { class: 'muted mono' }, 'Notice: Flood-overlap severity represents inundation exposure, not structural engineering inspection. Simulated demo inputs are labelled SIMULATED.'));
    root.appendChild(sheet);
  }

  function renderCurrentView(moveFocus) {
    const root = document.getElementById('view-root');
    if (!root) return;
    root.textContent = '';
    state.activeMap = null;
    state.activeVideoEl = null;

    const meta = ROUTES[state.route] || ROUTES.console;
    document.title = meta.title;
    updateNavHighlight();

    const header = el('div', { class: 'view-header' });
    const h1 = el('h1', { tabindex: '-1', id: 'view-heading' }, meta.heading);
    header.appendChild(h1);
    if (state.runId) {
      header.appendChild(el('span', { class: 'mono muted' }, `RUN ${state.runId.slice(0, 12)}`));
    }
    root.appendChild(header);

    if (state.errorMessage) {
      root.appendChild(el('div', { class: 'status-notice status-notice-error', role: 'alert' }, state.errorMessage));
    }

    if (state.route === 'console') renderConsoleView(root);
    else if (state.route === 'video') renderVideoView(root);
    else if (state.route === 'ledger') renderLedgerView(root);
    else if (state.route === 'plan') renderPlanView(root);
    else if (state.route === 'accuracy') renderAccuracyView(root);
    else if (state.route === 'exports') renderExportsView(root);
    else if (state.route === 'sitrep') renderSitrepView(root);

    if (moveFocus) {
      h1.focus();
    }
  }

  function bindLayerToggles() {
    const container = document.getElementById('layer-toggles');
    if (!container) return;
    container.addEventListener('change', (e) => {
      const input = e.target;
      if (!input || input.tagName !== 'INPUT') return;
      const layer = input.getAttribute('data-layer');
      if (!layer) return;
      state.visibility[layer] = Boolean(input.checked);
      if (state.activeMap) {
        state.activeMap.setData({ visibility: Object.assign({}, state.visibility) });
      }
      announce(`${layer} layer ${input.checked ? 'visible' : 'hidden'}.`);
    });
  }

  function bindKeyboard() {
    const dialog = document.getElementById('kbd-dialog');
    const openBtn = document.getElementById('btn-kbd-help');
    const closeBtn = document.getElementById('btn-kbd-close');

    const toggleHelp = () => {
      if (!dialog) return;
      if (dialog.open) {
        dialog.close();
      } else if (typeof dialog.showModal === 'function') {
        dialog.showModal();
      } else {
        dialog.setAttribute('open', '');
      }
    };

    if (openBtn) openBtn.addEventListener('click', toggleHelp);
    if (closeBtn) closeBtn.addEventListener('click', () => dialog && dialog.close());

    document.addEventListener('keydown', (e) => {
      const tag = e.target && e.target.tagName ? e.target.tagName.toUpperCase() : '';
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || (e.target && e.target.isContentEditable)) {
        return;
      }

      if (e.key === '?') {
        e.preventDefault();
        toggleHelp();
        return;
      }

      if ((e.key === 'j' || e.key === 'J' || e.key === 'k' || e.key === 'K') && state.zones.length > 0) {
        e.preventDefault();
        const ids = state.zones.map((z, idx) => z.zone_id || z.id || `Z${idx + 1}`);
        const cur = ids.indexOf(state.selectedZoneId);
        const delta = e.key === 'j' || e.key === 'J' ? 1 : -1;
        const nextIdx = cur < 0 ? 0 : (cur + delta + ids.length) % ids.length;
        state.selectedZoneId = ids[nextIdx];
        announce(`Selected priority zone ${state.selectedZoneId}.`);
        renderCurrentView(false);
        return;
      }

      if (state.activeVideoEl) {
        if (e.key === ' ') {
          e.preventDefault();
          if (state.activeVideoEl.paused) {
            state.activeVideoEl.play().catch(() => {});
            announce('Video playing.');
          } else {
            state.activeVideoEl.pause();
            announce('Video paused.');
          }
        } else if (e.key === '[') {
          e.preventDefault();
          state.activeVideoEl.currentTime = Math.max(0, state.activeVideoEl.currentTime - 2);
        } else if (e.key === ']') {
          e.preventDefault();
          state.activeVideoEl.currentTime = state.activeVideoEl.currentTime + 2;
        }
      }
    });
  }

  function init() {
    initTheme();
    bindLayerToggles();
    bindKeyboard();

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

  document.addEventListener('DOMContentLoaded', init);
})();
