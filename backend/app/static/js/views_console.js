/**
 * Console and Video views for Floodline (js/views_console.js).
 *
 * Responsibilities:
 * - Aggregate mission KPI counts (merged detections, inundation exposure, blocked roads, cut-off zones).
 * - Mount the interactive SVG VectorMap panel (shared across Console, Video, and Plan views).
 * - Render the Console view (KPI strip, tactical map, priority zone list + score bars, detection timeline).
 * - Render the Video view (annotated MP4 player + WebVTT captions, synced mini-map, detection table).
 */

import { announce } from './a11y.js';
import { badge, el, formatNum } from './dom.js';

/**
 * Compute summary KPI counts from the active run's detections, layers, and zones.
 *
 * @param {Record<string, any>} state - Global application state.
 * @returns {{
 *   totalDets: number,
 *   byClass: { person: number, vehicle: number, building: number },
 *   sev: { none: number, minor: number, major: number, inundated: number },
 *   totalRoads: number,
 *   blockedRoads: number,
 *   cutoffZones: number
 * }} Aggregated mission summary counts.
 */
export function computeSummaryCounts(state) {
  const dets = (state.detections && state.detections.features) || [];
  const byClass = { person: 0, vehicle: 0, building: 0 };
  for (const f of dets) {
    const c = String(
      (f.properties && (f.properties.class || f.properties.object_class)) || ''
    ).toLowerCase();
    if (c in byClass) byClass[c] += 1;
  }

  const bldgs = (state.layers && state.layers.buildings && state.layers.buildings.features) || [];
  const sev = { none: 0, minor: 0, major: 0, inundated: 0 };
  for (const f of bldgs) {
    const s = String(
      (f.properties && (f.properties.severity || f.properties.inundation_severity)) || 'none'
    ).toLowerCase();
    if (s in sev) sev[s] += 1;
  }

  const roads = (state.layers && state.layers.roads && state.layers.roads.features) || [];
  let blockedRoads = 0;
  for (const f of roads) {
    const p = f.properties || {};
    if (p.blocked || p.is_blocked || p.status === 'blocked') blockedRoads += 1;
  }

  const cutoffZones = state.zones.filter(
    (z) => z.isolated || z.cut_off || z.road_accessible === false
  ).length;

  return {
    totalDets: dets.length,
    byClass,
    sev,
    totalRoads: roads.length,
    blockedRoads,
    cutoffZones,
  };
}

/**
 * Create a self-contained SVG VectorMap panel with zoom/reset toolbar and
 * bidirectional zone/detection selection wiring.
 *
 * @param {{ title?: string, mini?: boolean }} options - Map panel title and compact mode flag.
 * @param {{ state: Record<string, any>, render: (moveFocus: boolean) => void }} ctx - App state & re-render handle.
 * @returns {HTMLElement} Configured map panel section element.
 */
export function createMapPanel(options, ctx) {
  const { state, render } = ctx;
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
      render(false);
    },
    onSelectDetection: (detId, props) => {
      state.selectedDetectionId = detId;
      announce(`Selected detection ${detId}.`);
      if (state.activeVideoEl && props && typeof props.video_time_s === 'number') {
        state.activeVideoEl.currentTime = props.video_time_s;
      }
      render(false);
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

/**
 * Render the primary Field Operations Console view: KPI strip, interactive
 * sector vector map, priority zone ranking with factor score bars, and
 * synced UAV detection timeline.
 *
 * @param {HTMLElement} root - View container element.
 * @param {{ state: Record<string, any>, render: (moveFocus: boolean) => void }} ctx - App state & re-render handle.
 * @returns {void}
 */
export function renderConsoleView(root, ctx) {
  const { state, render } = ctx;
  const counts = computeSummaryCounts(state);
  const kpi = el('section', { class: 'kpi-strip', 'aria-label': 'Mission summary counts' });

  const c1 = el('div', { class: 'kpi-cell' });
  c1.appendChild(el('div', { class: 'label-caps' }, 'Merged Detections'));
  c1.appendChild(el('div', { class: 'kpi-value' }, String(counts.totalDets)));
  c1.appendChild(
    el('div', { class: 'kpi-sub mono' }, `P:${counts.byClass.person} V:${counts.byClass.vehicle} B:${counts.byClass.building}`)
  );
  kpi.appendChild(c1);

  const c2 = el('div', { class: 'kpi-cell' });
  c2.appendChild(el('div', { class: 'label-caps' }, 'Inundation Exposure'));
  c2.appendChild(
    el('div', { class: 'kpi-value' }, String(counts.sev.minor + counts.sev.major + counts.sev.inundated))
  );
  c2.appendChild(
    el('div', { class: 'kpi-sub mono' }, `Inund:${counts.sev.inundated} Maj:${counts.sev.major} Min:${counts.sev.minor}`)
  );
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
    root.appendChild(
      el(
        'div',
        { class: 'status-notice' },
        'No active run yet. Select "Run demo mission" in the mission strip to execute the full assessment pipeline.'
      )
    );
  }

  const grid = el('div', { class: 'console-grid' });
  grid.appendChild(createMapPanel({ title: 'Sector Vector Map' }, ctx));

  // Right column: Priority Zones + Score Contributions
  const zonePanel = el('section', { class: 'panel', 'aria-label': 'Priority zones' });
  const zHeader = el('div', { class: 'panel-header' });
  zHeader.appendChild(el('h2', null, 'Priority Zones'));
  zHeader.appendChild(el('span', { class: 'label-caps' }, 'J / K to cycle'));
  zonePanel.appendChild(zHeader);

  if (state.zones.length === 0) {
    const body = el('div', { class: 'panel-body' });
    body.appendChild(
      el('p', { class: 'muted' }, 'No priority zones computed yet. Run the demo mission to rank flood clusters.')
    );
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
      top.appendChild(el('span', { class: 'zone-score' }, `Score ${formatNum(z.score || 0, 2)}`));
      btn.appendChild(top);

      const meta = el('div', { class: 'muted mono' });
      const pop = z.exposed_people_est ?? z.estimated_population ?? 0;
      const access =
        z.isolated || z.cut_off || z.road_accessible === false
          ? 'CUT OFF (Boat/Air)'
          : 'Road accessible';
      meta.textContent = `Est. exposed: ${pop} | ${access}`;
      btn.appendChild(meta);

      btn.addEventListener('click', () => {
        state.selectedZoneId = zid;
        announce(`Selected priority zone ${zid}.`);
        render(false);
      });
      li.appendChild(btn);
      ul.appendChild(li);
    });
    zonePanel.appendChild(ul);

    const detailZone = selectedZone || state.zones[0];
    if (detailZone) {
      const detBox = el('div', { class: 'zone-detail' });
      detBox.appendChild(
        el('h3', null, `Score Contributions — ${detailZone.zone_id || detailZone.id}`)
      );
      const chartMount = el('div');
      window.FloodlineCharts.renderScoreBars(
        chartMount,
        detailZone.contributions || detailZone.factor_contributions || {}
      );
      detBox.appendChild(chartMount);

      if (detailZone.rationale || detailZone.why) {
        detBox.appendChild(el('p', null, detailZone.rationale || detailZone.why));
      }
      if (detailZone.sensitivity_note || detailZone.sensitivity) {
        detBox.appendChild(
          el('p', { class: 'muted mono' }, `Sensitivity: ${detailZone.sensitivity_note || detailZone.sensitivity}`)
        );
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
    const sorted = features
      .slice()
      .sort(
        (a, b) =>
          Number((a.properties && a.properties.video_time_s) || 0) -
          Number((b.properties && b.properties.video_time_s) || 0)
      );
    sorted.slice(0, 32).forEach((f) => {
      const p = f.properties || {};
      const detId = p.id || p.track_id;
      const t = Number(p.video_time_s || 0);
      const tick = el(
        'button',
        {
          type: 'button',
          class:
            detId === state.selectedDetectionId
              ? 'timeline-tick timeline-tick-active'
              : 'timeline-tick',
        },
        `${t.toFixed(1)}s · ${p.class || 'obj'}`
      );
      tick.addEventListener('click', () => {
        state.selectedDetectionId = detId;
        announce(`Selected ${p.class || 'detection'} at ${t.toFixed(1)} seconds.`);
        render(false);
      });
      track.appendChild(tick);
    });
    tlBody.appendChild(track);
  }
  tlPanel.appendChild(tlBody);
  root.appendChild(tlPanel);
}

/**
 * Render the Annotated UAV Video view with native captions track, synced
 * location mini-map, and bidirectional detection table.
 *
 * @param {HTMLElement} root - View container element.
 * @param {{ state: Record<string, any>, render: (moveFocus: boolean) => void }} ctx - App state & re-render handle.
 * @returns {void}
 */
export function renderVideoView(root, ctx) {
  const { state } = ctx;
  if (!state.runId) {
    root.appendChild(
      el(
        'div',
        { class: 'status-notice' },
        'Run the demo mission to generate the annotated UAV video, WebVTT captions, and synced detections.'
      )
    );
    return;
  }

  const rid = encodeURIComponent(state.runId);
  const grid = el('div', { class: 'video-grid' });

  // Left: Native Video Player with WebVTT Captions Track
  const vidPanel = el('section', { class: 'panel', 'aria-label': 'Annotated UAV video player' });
  const vHeader = el('div', { class: 'panel-header' });
  vHeader.appendChild(el('h2', null, 'Annotated UAV Feed'));
  vHeader.appendChild(badge('SIMULATED UAV', 'badge-simulated'));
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
  vFoot.appendChild(
    el(
      'p',
      { class: 'muted' },
      'Controls: Space play/pause, [ and ] scrub 2 seconds. Clicking any detection row seeks the video and highlights its georeferenced marker.'
    )
  );
  vidPanel.appendChild(vFoot);
  grid.appendChild(vidPanel);
  state.activeVideoEl = video;

  // Right: Mini-map synced with video playback and table clicks
  grid.appendChild(createMapPanel({ title: 'Synced Location Mini-Map', mini: true }, ctx));
  root.appendChild(grid);

  // Bottom: Live Georeferenced Detections Table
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
    ['ID', 'Class', 'Conf', 'Time (s)', 'Location (WGS84)', 'Zone', 'Backend'].forEach((h) =>
      hr.appendChild(el('th', null, h))
    );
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
      tr.appendChild(el('td', { class: 'num' }, formatNum(p.confidence || 0, 2)));
      tr.appendChild(el('td', { class: 'num' }, t.toFixed(1)));
      tr.appendChild(
        el('td', { class: 'mono' }, `${formatNum(coords[1], 5)}N, ${formatNum(coords[0], 5)}E`)
      );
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

    // Synchronize active table row and map marker as the video plays.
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
