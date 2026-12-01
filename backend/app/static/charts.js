/**
 * Floodline Hand-Written SVG Charts (charts.js)
 * Zero chart libraries, zero inline style attributes (strict CSP compliant).
 * Provides:
 *   1. renderErrorCdf(container, report): Georeferencing Error CDF with 10 m target line.
 *   2. renderScoreBars(container, contributions): Priority zone factor contribution bars.
 */
(function (global) {
  'use strict';

  const SVG_NS = 'http://www.w3.org/2000/svg';

  const CURVE_PALETTE = [
    { stroke: 'var(--water)', dash: '' },
    { stroke: 'var(--ok)', dash: '6 3' },
    { stroke: 'var(--warn)', dash: '2 2' },
    { stroke: 'var(--ink)', dash: '8 3 2 3' },
    { stroke: 'var(--sev-major)', dash: '4 2' },
    { stroke: 'var(--ink-2)', dash: '10 4' },
  ];

  function svgEl(tag, attrs) {
    const el = document.createElementNS(SVG_NS, tag);
    if (attrs) {
      for (const [k, v] of Object.entries(attrs)) {
        if (v !== undefined && v !== null) el.setAttribute(k, String(v));
      }
    }
    return el;
  }

  function renderErrorCdf(container, report) {
    container.textContent = '';
    const conditions = (report && (report.conditions || report.results)) || [];
    const targetM = Number((report && report.target_mean_error_m) || 10.0);

    if (conditions.length === 0) {
      const p = document.createElement('p');
      p.className = 'muted';
      p.textContent = 'No evaluation CDF curves available.';
      container.appendChild(p);
      return;
    }

    const width = 680;
    const height = 310;
    const padL = 54;
    const padR = 24;
    const padT = 24;
    const padB = 46;
    const plotW = width - padL - padR;
    const plotH = height - padT - padB;

    // Determine x-axis domain (metres)
    let maxErr = Math.max(targetM * 1.6, 20);
    for (const c of conditions) {
      const pts = c.cdf || c.cdf_points || [];
      for (const pt of pts) {
        const xVal = Array.isArray(pt) ? pt[0] : pt.error_m ?? pt.x ?? 0;
        if (xVal > maxErr) maxErr = xVal;
      }
      if (typeof c.p95_m === 'number' && c.p95_m * 1.15 > maxErr) {
        maxErr = c.p95_m * 1.15;
      }
    }
    maxErr = Math.ceil(maxErr / 5) * 5;

    const sx = (m) => padL + (Math.min(m, maxErr) / maxErr) * plotW;
    const sy = (p) => padT + (1 - Math.max(0, Math.min(1, p))) * plotH;

    const svg = svgEl('svg', {
      class: 'chart-svg',
      viewBox: `0 0 ${width} ${height}`,
      role: 'img',
      'aria-label': `Georeferencing positional error CDF against ${targetM} metre target`,
    });

    // Horizontal gridlines (0.0 to 1.0)
    for (let i = 0; i <= 4; i += 1) {
      const p = i * 0.25;
      const y = sy(p);
      svg.appendChild(svgEl('line', { x1: padL, y1: y.toFixed(1), x2: width - padR, y2: y.toFixed(1), class: 'chart-grid' }));
      const lbl = svgEl('text', { x: padL - 8, y: (y + 4).toFixed(1), 'text-anchor': 'end', class: 'chart-text' });
      lbl.textContent = `${Math.round(p * 100)}%`;
      svg.appendChild(lbl);
    }

    // Vertical gridlines
    const step = maxErr <= 25 ? 5 : 10;
    for (let m = 0; m <= maxErr; m += step) {
      const x = sx(m);
      svg.appendChild(svgEl('line', { x1: x.toFixed(1), y1: padT, x2: x.toFixed(1), y2: height - padB, class: 'chart-grid' }));
      const lbl = svgEl('text', { x: x.toFixed(1), y: (height - padB + 16).toFixed(1), 'text-anchor': 'middle', class: 'chart-text' });
      lbl.textContent = `${m}m`;
      svg.appendChild(lbl);
    }

    // Axes
    svg.appendChild(svgEl('line', { x1: padL, y1: padT, x2: padL, y2: height - padB, class: 'chart-axis' }));
    svg.appendChild(svgEl('line', { x1: padL, y1: height - padB, x2: width - padR, y2: height - padB, class: 'chart-axis' }));

    // Axis titles
    const xTitle = svgEl('text', { x: padL + plotW / 2, y: height - 8, 'text-anchor': 'middle', class: 'chart-text-strong' });
    xTitle.textContent = 'Horizontal Positional Error (metres, local ENU)';
    svg.appendChild(xTitle);

    const yTitle = svgEl('text', {
      x: 14,
      y: padT + plotH / 2,
      'text-anchor': 'middle',
      transform: `rotate(-90 14 ${padT + plotH / 2})`,
      class: 'chart-text-strong',
    });
    yTitle.textContent = 'Cumulative Probability';
    svg.appendChild(yTitle);

    // 10 m target reference line
    const tx = sx(targetM);
    svg.appendChild(svgEl('line', { x1: tx.toFixed(1), y1: padT, x2: tx.toFixed(1), y2: height - padB, class: 'chart-target' }));
    const tLbl = svgEl('text', { x: (tx + 5).toFixed(1), y: (padT + 12).toFixed(1), class: 'chart-text-strong' });
    tLbl.textContent = `Target ${targetM} m`;
    svg.appendChild(tLbl);

    // Per-condition CDF curves (show up to 6 cleanly, or all if <= 9)
    conditions.forEach((c, idx) => {
      const style = CURVE_PALETTE[idx % CURVE_PALETTE.length];
      let pts = c.cdf || c.cdf_points || [];
      if (!Array.isArray(pts) || pts.length < 2) {
        // Synthesize monotonic piecewise summary curve from median/mean/p95 if raw CDF points omitted
        const med = Number(c.median_m || c.mean_m || 2);
        const p95 = Number(c.p95_m || med * 1.8);
        pts = [
          [0, 0],
          [med * 0.5, 0.2],
          [med, 0.5],
          [p95, 0.95],
          [Math.min(maxErr, p95 * 1.15), 1.0],
        ];
      }
      let d = '';
      for (let i = 0; i < pts.length; i += 1) {
        const pt = pts[i];
        const xv = Array.isArray(pt) ? pt[0] : pt.error_m ?? pt.x ?? 0;
        const yv = Array.isArray(pt) ? pt[1] : pt.prob ?? pt.cdf ?? pt.y ?? 0;
        d += (i === 0 ? 'M' : 'L') + sx(xv).toFixed(1) + ' ' + sy(yv).toFixed(1) + ' ';
      }
      const path = svgEl('path', {
        d: d.trim(),
        fill: 'none',
        stroke: style.stroke,
        'stroke-width': '2',
        'stroke-dasharray': style.dash || undefined,
      });
      const title = svgEl('title');
      const label = c.label || `${c.altitude_m}m / ${c.off_nadir_deg}deg`;
      title.textContent = `${label}: mean ${Number(c.mean_m || 0).toFixed(2)}m, P95 ${Number(c.p95_m || 0).toFixed(2)}m`;
      path.appendChild(title);
      svg.appendChild(path);
    });

    container.appendChild(svg);
  }

  function renderScoreBars(container, contributions) {
    container.textContent = '';
    const entries = Array.isArray(contributions)
      ? contributions.map((item) => [item.factor || item.name || 'Factor', Number(item.contribution ?? item.value ?? 0)])
      : contributions && typeof contributions === 'object'
        ? Object.entries(contributions).map(([k, v]) => [k, Number(v || 0)])
        : [];

    if (entries.length === 0) {
      const p = document.createElement('p');
      p.className = 'muted';
      p.textContent = 'No factor breakdown available for this zone.';
      container.appendChild(p);
      return;
    }

    const rowH = 24;
    const width = 340;
    const height = entries.length * rowH + 8;
    const labelW = 148;
    const barMaxW = 132;
    const maxVal = Math.max(1, ...entries.map((e) => e[1]));

    const svg = svgEl('svg', {
      class: 'chart-svg',
      viewBox: `0 0 ${width} ${height}`,
      role: 'img',
      'aria-label': 'Priority score factor contributions',
    });

    entries.forEach(([name, val], i) => {
      const y = i * rowH + 4;
      const cleanName = String(name).replace(/_/g, ' ');
      const lbl = svgEl('text', { x: '4', y: String(y + 14), class: 'chart-text' });
      lbl.textContent = cleanName.length > 21 ? `${cleanName.slice(0, 20)}...` : cleanName;
      svg.appendChild(lbl);

      svg.appendChild(
        svgEl('rect', {
          x: String(labelW),
          y: String(y + 4),
          width: String(barMaxW),
          height: '12',
          fill: 'var(--bg-inset)',
          stroke: 'var(--hairline)',
          'stroke-width': '1',
        })
      );

      const barW = Math.max(2, (Math.max(0, val) / maxVal) * barMaxW);
      svg.appendChild(
        svgEl('rect', {
          x: String(labelW),
          y: String(y + 4),
          width: barW.toFixed(1),
          height: '12',
          fill: i === 0 ? 'var(--signal)' : 'var(--water)',
        })
      );

      const num = svgEl('text', {
        x: String(labelW + barMaxW + 8),
        y: String(y + 14),
        class: 'chart-text-strong',
      });
      num.textContent = val.toFixed(3);
      svg.appendChild(num);
    });

    container.appendChild(svg);
  }

  global.FloodlineCharts = { renderErrorCdf, renderScoreBars };
})(window);
