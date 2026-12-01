/**
 * Floodline Interactive SVG Vector Map Renderer (map.js)
 * Pure-JS vector cartography: zero external tile servers, zero inline style attributes.
 * Supports pan/zoom, scale bar, north arrow, AOI, flood hatch polygons, roads (open/blocked),
 * buildings (severity colour + pattern), facilities, class-shaped detections, priority zones,
 * highlighted response routes, and bidirectional selection sync.
 */
(function (global) {
  'use strict';

  const SVG_NS = 'http://www.w3.org/2000/svg';

  function svgEl(tag, attrs) {
    const el = document.createElementNS(SVG_NS, tag);
    if (attrs) {
      for (const [k, v] of Object.entries(attrs)) {
        if (v !== undefined && v !== null) {
          el.setAttribute(k, String(v));
        }
      }
    }
    return el;
  }

  function extractCoords(geojson) {
    const pts = [];
    if (!geojson) return pts;
    const features = Array.isArray(geojson.features)
      ? geojson.features
      : geojson.type === 'Feature'
        ? [geojson]
        : [];
    function walk(c) {
      if (!Array.isArray(c) || c.length === 0) return;
      if (typeof c[0] === 'number' && typeof c[1] === 'number') {
        pts.push([c[0], c[1]]);
      } else {
        for (const item of c) walk(item);
      }
    }
    for (const f of features) {
      if (f && f.geometry && f.geometry.coordinates) {
        walk(f.geometry.coordinates);
      }
    }
    return pts;
  }

  function computeBounds(data) {
    const pts = [];
    const layers = data.layers || {};
    pts.push(...extractCoords(layers.aoi));
    pts.push(...extractCoords(layers.flood));
    pts.push(...extractCoords(layers.flood_polygons));
    pts.push(...extractCoords(layers.buildings));
    pts.push(...extractCoords(layers.roads));
    pts.push(...extractCoords(layers.facilities));
    pts.push(...extractCoords(data.detections));

    if (pts.length === 0) {
      // Fallback to Adyar South Survey Sector bounds
      return { minLon: 80.2413, maxLon: 80.2487, minLat: 13.0013, maxLat: 13.0087 };
    }
    let minLon = Infinity;
    let maxLon = -Infinity;
    let minLat = Infinity;
    let maxLat = -Infinity;
    for (const [lon, lat] of pts) {
      if (lon < minLon) minLon = lon;
      if (lon > maxLon) maxLon = lon;
      if (lat < minLat) minLat = lat;
      if (lat > maxLat) maxLat = lat;
    }
    const padLon = Math.max((maxLon - minLon) * 0.08, 0.0005);
    const padLat = Math.max((maxLat - minLat) * 0.08, 0.0005);
    return {
      minLon: minLon - padLon,
      maxLon: maxLon + padLon,
      minLat: minLat - padLat,
      maxLat: maxLat + padLat,
    };
  }

  function hexPoints(cx, cy, r) {
    const pts = [];
    for (let i = 0; i < 6; i += 1) {
      const a = (Math.PI / 3) * i - Math.PI / 6;
      pts.push(`${(cx + r * Math.cos(a)).toFixed(1)},${(cy + r * Math.sin(a)).toFixed(1)}`);
    }
    return pts.join(' ');
  }

  function diamondPoints(cx, cy, r) {
    return `${cx},${cy - r} ${cx + r},${cy} ${cx},${cy + r} ${cx - r},${cy}`;
  }

  class VectorMap {
    constructor(container, options) {
      this.container = container;
      this.options = options || {};
      this.width = this.options.width || 800;
      this.height = this.options.height || 520;
      this.zoom = 1;
      this.panX = 0;
      this.panY = 0;
      this.dragging = false;
      this.dragStart = { x: 0, y: 0 };
      this.bounds = null;
      this.data = {
        layers: {},
        detections: null,
        zones: [],
        plan: null,
        visibility: {
          flood: true,
          buildings: true,
          roads: true,
          facilities: true,
          detections: true,
          zones: true,
          routes: true,
        },
        selectedZoneId: null,
        selectedDetectionId: null,
        selectedAssignmentId: null,
      };
      this.svg = null;
      this.readoutEl = null;
      this._initDom();
    }

    _initDom() {
      this.container.textContent = '';
      const frame = document.createElement('div');
      frame.className = 'map-frame';

      const svg = svgEl('svg', {
        class: this.options.mini ? 'map-svg map-svg-mini' : 'map-svg',
        viewBox: `0 0 ${this.width} ${this.height}`,
        role: 'img',
        'aria-label': this.options.ariaLabel || 'Survey sector vector map',
        tabindex: '0',
      });

      this._attachInteractions(svg);
      frame.appendChild(svg);

      const readout = document.createElement('div');
      readout.className = 'map-readout';
      readout.textContent = 'CRS: WGS84 / Local ENU | Pan: drag | Zoom: wheel or +/-';
      frame.appendChild(readout);

      this.container.appendChild(frame);
      this.svg = svg;
      this.readoutEl = readout;
    }

    _attachInteractions(svg) {
      svg.addEventListener('pointerdown', (e) => {
        if (e.target && e.target.getAttribute('data-interactive') === 'true') return;
        this.dragging = true;
        this.dragStart = { x: e.clientX, y: e.clientY };
        svg.setPointerCapture(e.pointerId);
      });

      svg.addEventListener('pointermove', (e) => {
        if (this.bounds && this.readoutEl) {
          const rect = svg.getBoundingClientRect();
          const sx = ((e.clientX - rect.left) / Math.max(rect.width, 1)) * this.width;
          const sy = ((e.clientY - rect.top) / Math.max(rect.height, 1)) * this.height;
          const [lon, lat] = this.unproject(sx, sy);
          this.readoutEl.textContent = `WGS84 ${lat.toFixed(5)}N, ${lon.toFixed(5)}E | Zoom ${this.zoom.toFixed(1)}x`;
        }
        if (!this.dragging) return;
        const rect = svg.getBoundingClientRect();
        const scaleX = this.width / Math.max(rect.width, 1);
        const scaleY = this.height / Math.max(rect.height, 1);
        const dx = (e.clientX - this.dragStart.x) * scaleX;
        const dy = (e.clientY - this.dragStart.y) * scaleY;
        this.dragStart = { x: e.clientX, y: e.clientY };
        this.panX += dx;
        this.panY += dy;
        this._applyTransform();
      });

      const stopDrag = () => {
        this.dragging = false;
      };
      svg.addEventListener('pointerup', stopDrag);
      svg.addEventListener('pointercancel', stopDrag);

      svg.addEventListener(
        'wheel',
        (e) => {
          e.preventDefault();
          const factor = e.deltaY < 0 ? 1.18 : 0.85;
          this.setZoom(this.zoom * factor);
        },
        { passive: false }
      );

      svg.addEventListener('keydown', (e) => {
        if (e.key === '+' || e.key === '=') {
          e.preventDefault();
          this.setZoom(this.zoom * 1.2);
        } else if (e.key === '-' || e.key === '_') {
          e.preventDefault();
          this.setZoom(this.zoom * 0.82);
        } else if (e.key === '0') {
          e.preventDefault();
          this.resetView();
        } else if (e.key === 'ArrowLeft') {
          e.preventDefault();
          this.panX += 30;
          this._applyTransform();
        } else if (e.key === 'ArrowRight') {
          e.preventDefault();
          this.panX -= 30;
          this._applyTransform();
        } else if (e.key === 'ArrowUp') {
          e.preventDefault();
          this.panY += 30;
          this._applyTransform();
        } else if (e.key === 'ArrowDown') {
          e.preventDefault();
          this.panY -= 30;
          this._applyTransform();
        }
      });
    }

    setZoom(nextZoom) {
      const clamped = Math.max(0.75, Math.min(8, nextZoom));
      const cx = this.width / 2;
      const cy = this.height / 2;
      const ratio = clamped / this.zoom;
      this.panX = cx - (cx - this.panX) * ratio;
      this.panY = cy - (cy - this.panY) * ratio;
      this.zoom = clamped;
      this._applyTransform();
      this._updateScaleBar();
    }

    resetView() {
      this.zoom = 1;
      this.panX = 0;
      this.panY = 0;
      this._applyTransform();
      this._updateScaleBar();
    }

    _applyTransform() {
      const vp = this.svg && this.svg.querySelector('#map-viewport');
      if (vp) {
        vp.setAttribute('transform', `translate(${this.panX.toFixed(1)} ${this.panY.toFixed(1)}) scale(${this.zoom.toFixed(3)})`);
      }
    }

    project(lon, lat) {
      const b = this.bounds;
      const pad = 28;
      const usableW = this.width - pad * 2;
      const usableH = this.height - pad * 2;
      const meanLatRad = (((b.minLat + b.maxLat) / 2) * Math.PI) / 180;
      const cosLat = Math.cos(meanLatRad);
      const spanX = Math.max((b.maxLon - b.minLon) * cosLat, 1e-6);
      const spanY = Math.max(b.maxLat - b.minLat, 1e-6);
      const scale = Math.min(usableW / spanX, usableH / spanY);
      const offsetX = pad + (usableW - spanX * scale) / 2;
      const offsetY = pad + (usableH - spanY * scale) / 2;
      const x = offsetX + (lon - b.minLon) * cosLat * scale;
      const y = offsetY + (b.maxLat - lat) * scale;
      return [x, y];
    }

    unproject(sx, sy) {
      const b = this.bounds;
      const vx = (sx - this.panX) / this.zoom;
      const vy = (sy - this.panY) / this.zoom;
      const pad = 28;
      const usableW = this.width - pad * 2;
      const usableH = this.height - pad * 2;
      const meanLatRad = (((b.minLat + b.maxLat) / 2) * Math.PI) / 180;
      const cosLat = Math.cos(meanLatRad);
      const spanX = Math.max((b.maxLon - b.minLon) * cosLat, 1e-6);
      const spanY = Math.max(b.maxLat - b.minLat, 1e-6);
      const scale = Math.min(usableW / spanX, usableH / spanY);
      const offsetX = pad + (usableW - spanX * scale) / 2;
      const offsetY = pad + (usableH - spanY * scale) / 2;
      const lon = b.minLon + (vx - offsetX) / (cosLat * scale);
      const lat = b.maxLat - (vy - offsetY) / scale;
      return [lon, lat];
    }

    _ringToPath(ring) {
      if (!Array.isArray(ring) || ring.length === 0) return '';
      let d = '';
      for (let i = 0; i < ring.length; i += 1) {
        const [x, y] = this.project(ring[i][0], ring[i][1]);
        d += (i === 0 ? 'M' : 'L') + x.toFixed(1) + ' ' + y.toFixed(1) + ' ';
      }
      return d + 'Z';
    }

    _lineToPath(coords) {
      if (!Array.isArray(coords) || coords.length === 0) return '';
      let d = '';
      for (let i = 0; i < coords.length; i += 1) {
        const [x, y] = this.project(coords[i][0], coords[i][1]);
        d += (i === 0 ? 'M' : 'L') + x.toFixed(1) + ' ' + y.toFixed(1) + ' ';
      }
      return d.trim();
    }

    _geomToPaths(geom) {
      const paths = [];
      if (!geom) return paths;
      if (geom.type === 'Polygon') {
        paths.push(geom.coordinates.map((r) => this._ringToPath(r)).join(' '));
      } else if (geom.type === 'MultiPolygon') {
        for (const poly of geom.coordinates) {
          paths.push(poly.map((r) => this._ringToPath(r)).join(' '));
        }
      } else if (geom.type === 'LineString') {
        paths.push(this._lineToPath(geom.coordinates));
      } else if (geom.type === 'MultiLineString') {
        for (const line of geom.coordinates) {
          paths.push(this._lineToPath(line));
        }
      }
      return paths;
    }

    setData(partial) {
      this.data = Object.assign({}, this.data, partial);
      this.bounds = computeBounds(this.data);
      this.render();
    }

    render() {
      const svg = this.svg;
      if (!svg) return;
      while (svg.firstChild) svg.removeChild(svg.firstChild);

      if (!this.bounds) {
        this.bounds = computeBounds(this.data);
      }

      // Definitions: flood hatch pattern
      const defs = svgEl('defs');
      const pat = svgEl('pattern', {
        id: 'flood-hatch',
        width: '8',
        height: '8',
        patternUnits: 'userSpaceOnUse',
        patternTransform: 'rotate(45)',
      });
      pat.appendChild(svgEl('rect', { width: '8', height: '8', fill: 'var(--water-fill)', 'fill-opacity': '0.18' }));
      pat.appendChild(svgEl('line', { x1: '0', y1: '0', x2: '0', y2: '8', stroke: 'var(--water)', 'stroke-width': '1.6', 'stroke-opacity': '0.55' }));
      defs.appendChild(pat);
      svg.appendChild(defs);

      const vp = svgEl('g', {
        id: 'map-viewport',
        transform: `translate(${this.panX.toFixed(1)} ${this.panY.toFixed(1)}) scale(${this.zoom.toFixed(3)})`,
      });
      svg.appendChild(vp);

      // Survey graticule grid
      const gridGroup = svgEl('g', { 'aria-hidden': 'true' });
      for (let gx = 80; gx < this.width; gx += 80) {
        gridGroup.appendChild(svgEl('line', { x1: gx, y1: 0, x2: gx, y2: this.height, class: 'map-grid-line' }));
      }
      for (let gy = 80; gy < this.height; gy += 80) {
        gridGroup.appendChild(svgEl('line', { x1: 0, y1: gy, x2: this.width, y2: gy, class: 'map-grid-line' }));
      }
      vp.appendChild(gridGroup);

      const layers = this.data.layers || {};
      const vis = this.data.visibility || {};

      // 1. AOI Boundary
      if (layers.aoi && Array.isArray(layers.aoi.features)) {
        const g = svgEl('g', { 'data-layer': 'aoi' });
        for (const f of layers.aoi.features) {
          for (const d of this._geomToPaths(f.geometry)) {
            g.appendChild(svgEl('path', { d, class: 'map-aoi' }));
          }
        }
        vp.appendChild(g);
      }

      // 2. Flood Polygons (hatch fill)
      const floodLayer = layers.flood || layers.flood_polygons;
      if (vis.flood !== false && floodLayer && Array.isArray(floodLayer.features)) {
        const g = svgEl('g', { 'data-layer': 'flood' });
        for (const f of floodLayer.features) {
          for (const d of this._geomToPaths(f.geometry)) {
            g.appendChild(svgEl('path', { d, class: 'map-flood-poly' }));
          }
        }
        vp.appendChild(g);
      }

      // 3. Roads (open vs blocked dashed)
      if (vis.roads !== false && layers.roads && Array.isArray(layers.roads.features)) {
        const g = svgEl('g', { 'data-layer': 'roads' });
        for (const f of layers.roads.features) {
          const props = f.properties || {};
          const blocked = Boolean(props.blocked || props.is_blocked || props.status === 'blocked');
          for (const d of this._geomToPaths(f.geometry)) {
            g.appendChild(
              svgEl('path', {
                d,
                class: blocked ? 'map-road map-road-blocked' : 'map-road',
              })
            );
          }
        }
        vp.appendChild(g);
      }

      // 4. Buildings (coloured by inundation exposure severity)
      if (vis.buildings !== false && layers.buildings && Array.isArray(layers.buildings.features)) {
        const g = svgEl('g', { 'data-layer': 'buildings' });
        for (const f of layers.buildings.features) {
          const props = f.properties || {};
          const sev = String(props.severity || props.inundation_severity || 'none').toLowerCase();
          const sevClass = ['none', 'minor', 'major', 'inundated'].includes(sev) ? sev : 'none';
          for (const d of this._geomToPaths(f.geometry)) {
            const p = svgEl('path', {
              d,
              class: `map-building map-building-${sevClass}`,
            });
            const title = svgEl('title');
            title.textContent = `${props.id || 'Building'} — Inundation exposure: ${sevClass}`;
            p.appendChild(title);
            g.appendChild(p);
          }
        }
        vp.appendChild(g);
      }

      // 5. Response Routes (from Plan assignments)
      const assignments = (this.data.plan && this.data.plan.assignments) || [];
      if (vis.routes !== false && assignments.length > 0) {
        const g = svgEl('g', { 'data-layer': 'routes' });
        for (const asg of assignments) {
          const coords =
            (asg.route_geojson && asg.route_geojson.coordinates) ||
            (asg.route && asg.route.coordinates) ||
            asg.route_coords ||
            null;
          if (!Array.isArray(coords) || coords.length < 2) continue;
          const isSelected =
            this.data.selectedAssignmentId &&
            (asg.unit_id === this.data.selectedAssignmentId || asg.id === this.data.selectedAssignmentId);
          const d = this._lineToPath(coords);
          const path = svgEl('path', {
            d,
            class: isSelected ? 'map-route map-route-active' : 'map-route',
          });
          const title = svgEl('title');
          title.textContent = `Route: ${asg.unit_id || 'Unit'} -> ${asg.zone_id || 'Zone'}`;
          path.appendChild(title);
          g.appendChild(path);
        }
        vp.appendChild(g);
      }

      // 6. Critical Facilities (diamonds)
      if (vis.facilities !== false && layers.facilities && Array.isArray(layers.facilities.features)) {
        const g = svgEl('g', { 'data-layer': 'facilities' });
        for (const f of layers.facilities.features) {
          if (!f.geometry || f.geometry.type !== 'Point') continue;
          const [x, y] = this.project(f.geometry.coordinates[0], f.geometry.coordinates[1]);
          const props = f.properties || {};
          const poly = svgEl('polygon', {
            points: diamondPoints(x, y, 6),
            class: 'map-facility',
          });
          const title = svgEl('title');
          title.textContent = `${props.name || props.id || 'Facility'} (${props.type || props.category || 'critical'})`;
          poly.appendChild(title);
          g.appendChild(poly);
        }
        vp.appendChild(g);
      }

      // 7. Priority Zones (rings + rank labels)
      const zones = Array.isArray(this.data.zones) ? this.data.zones : [];
      if (vis.zones !== false && zones.length > 0) {
        const g = svgEl('g', { 'data-layer': 'zones' });
        zones.forEach((z, idx) => {
          const lat = z.centroid_lat_deg ?? z.lat_deg ?? (z.centroid && z.centroid[1]);
          const lon = z.centroid_lon_deg ?? z.lon_deg ?? (z.centroid && z.centroid[0]);
          if (typeof lat !== 'number' || typeof lon !== 'number') return;
          const [x, y] = this.project(lon, lat);
          const zid = z.zone_id || z.id || `Z${idx + 1}`;
          const active = this.data.selectedZoneId === zid;
          const ring = svgEl('circle', {
            cx: x.toFixed(1),
            cy: y.toFixed(1),
            r: active ? '22' : '18',
            class: active ? 'map-zone-ring map-zone-ring-active' : 'map-zone-ring',
            'data-interactive': 'true',
          });
          ring.addEventListener('click', () => {
            if (typeof this.options.onSelectZone === 'function') {
              this.options.onSelectZone(zid);
            }
          });
          const title = svgEl('title');
          title.textContent = `Zone ${zid} (Rank #${z.rank || idx + 1}, score ${Number(z.score || 0).toFixed(2)})`;
          ring.appendChild(title);
          g.appendChild(ring);

          const label = svgEl('text', {
            x: (x + 20).toFixed(1),
            y: (y - 12).toFixed(1),
            class: 'map-label',
          });
          label.textContent = `#${z.rank || idx + 1} ${zid}`;
          g.appendChild(label);
        });
        vp.appendChild(g);
      }

      // 8. Georeferenced Detections (class-specific shapes: person circle, vehicle square, building hexagon)
      const detFeatures = (this.data.detections && this.data.detections.features) || [];
      if (vis.detections !== false && detFeatures.length > 0) {
        const g = svgEl('g', { 'data-layer': 'detections' });
        for (const f of detFeatures) {
          if (!f.geometry || f.geometry.type !== 'Point') continue;
          const [x, y] = this.project(f.geometry.coordinates[0], f.geometry.coordinates[1]);
          const props = f.properties || {};
          const cls = String(props.class || props.object_class || 'person').toLowerCase();
          const detId = props.id || props.track_id;
          const active = this.data.selectedDetectionId && detId === this.data.selectedDetectionId;

          if (active) {
            g.appendChild(
              svgEl('circle', {
                cx: x.toFixed(1),
                cy: y.toFixed(1),
                r: '11',
                class: 'map-pulse-ring',
              })
            );
          }

          let shape;
          const clsMod = cls === 'vehicle' ? 'vehicle' : cls === 'building' ? 'building' : 'person';
          const shapeClass = `map-detection map-detection-${clsMod}${active ? ' map-detection-active' : ''}`;
          if (clsMod === 'vehicle') {
            shape = svgEl('rect', {
              x: (x - 4.5).toFixed(1),
              y: (y - 4.5).toFixed(1),
              width: '9',
              height: '9',
              class: shapeClass,
              'data-interactive': 'true',
            });
          } else if (clsMod === 'building') {
            shape = svgEl('polygon', {
              points: hexPoints(x, y, 5.5),
              class: shapeClass,
              'data-interactive': 'true',
            });
          } else {
            shape = svgEl('circle', {
              cx: x.toFixed(1),
              cy: y.toFixed(1),
              r: '5',
              class: shapeClass,
              'data-interactive': 'true',
            });
          }

          shape.addEventListener('click', () => {
            if (typeof this.options.onSelectDetection === 'function') {
              this.options.onSelectDetection(detId, props);
            }
          });
          const title = svgEl('title');
          title.textContent = `${cls} ${detId || ''} (conf ${Number(props.confidence || 0).toFixed(2)}, t=${Number(props.video_time_s || 0).toFixed(1)}s)`;
          shape.appendChild(title);
          g.appendChild(shape);
        }
        vp.appendChild(g);
      }

      // 9. Cartographic Overlays: North Arrow + Scale Bar (screen space)
      this._renderOverlays(svg);
    }

    _renderOverlays(svg) {
      const overlay = svgEl('g', { id: 'map-overlays', 'aria-hidden': 'true' });

      // North arrow (top-right)
      const nx = this.width - 34;
      const ny = 34;
      overlay.appendChild(svgEl('rect', { x: nx - 16, y: ny - 22, width: '32', height: '42', fill: 'var(--bg-surface)', stroke: 'var(--hairline-strong)', 'stroke-width': '1' }));
      overlay.appendChild(svgEl('polygon', { points: `${nx},${ny - 15} ${nx + 6},${ny + 2} ${nx},${ny - 2} ${nx - 6},${ny + 2}`, fill: 'var(--ink)' }));
      const nText = svgEl('text', { x: nx, y: ny + 15, 'text-anchor': 'middle', class: 'chart-text-strong' });
      nText.textContent = 'N';
      overlay.appendChild(nText);

      // Scale bar (bottom-left)
      const sx = 16;
      const sy = this.height - 26;
      overlay.appendChild(svgEl('rect', { x: sx - 6, y: sy - 16, width: '112', height: '26', fill: 'var(--bg-surface)', stroke: 'var(--hairline-strong)', 'stroke-width': '1' }));
      overlay.appendChild(svgEl('line', { x1: sx, y1: sy, x2: sx + 80, y2: sy, stroke: 'var(--ink)', 'stroke-width': '2' }));
      overlay.appendChild(svgEl('line', { x1: sx, y1: sy - 4, x2: sx, y2: sy + 2, stroke: 'var(--ink)', 'stroke-width': '1.5' }));
      overlay.appendChild(svgEl('line', { x1: sx + 80, y1: sy - 4, x2: sx + 80, y2: sy + 2, stroke: 'var(--ink)', 'stroke-width': '1.5' }));
      const sLabel = svgEl('text', { id: 'map-scale-label', x: sx + 40, y: sy - 5, 'text-anchor': 'middle', class: 'chart-text-strong' });
      sLabel.textContent = this._computeScaleMeters(80);
      overlay.appendChild(sLabel);

      svg.appendChild(overlay);
    }

    _computeScaleMeters(pxLen) {
      if (!this.bounds) return '100 m';
      const [lon1, lat1] = this.unproject(100, this.height / 2);
      const [lon2, lat2] = this.unproject(100 + pxLen, this.height / 2);
      const dLat = (lat2 - lat1) * 111320;
      const dLon = (lon2 - lon1) * 111320 * Math.cos((((lat1 + lat2) / 2) * Math.PI) / 180);
      const distM = Math.hypot(dLat, dLon);
      if (!Number.isFinite(distM) || distM <= 0) return '100 m';
      return distM >= 1000 ? `${(distM / 1000).toFixed(2)} km` : `${Math.round(distM)} m`;
    }

    _updateScaleBar() {
      const el = this.svg && this.svg.querySelector('#map-scale-label');
      if (el) el.textContent = this._computeScaleMeters(80);
    }
  }

  global.FloodlineMap = { VectorMap };
})(window);
