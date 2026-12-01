/**
 * Floodline Field-Operations Console (React 18 + TypeScript strict).
 * Survey-sheet design system, WCAG 2.1 AA landmarks, keyboard navigation (J/K/?),
 * dark/light theme toggle, aria-live announcer, and bidirectional zone selection sync.
 */

import React, { useCallback, useEffect, useRef, useState } from 'react';
import { apiClient } from './api/client';
import type {
  AgentTraceEntry,
  GeorefEvaluationReport,
  MissionMetadata,
  PriorityZone,
  ResourcePlan,
} from './api/types';

export type RouteId = 'console' | 'video' | 'ledger' | 'plan' | 'accuracy' | 'exports' | 'sitrep';

const ROUTE_TITLES: Record<RouteId, { title: string; heading: string }> = {
  console: { title: 'Console — Floodline', heading: 'Field Operations Console' },
  video: { title: 'Video — Floodline', heading: 'Annotated UAV Video and Detections' },
  ledger: { title: 'Agent Ledger — Floodline', heading: 'Agent Execution Ledger' },
  plan: { title: 'Resource Plan — Floodline', heading: 'Resource Deployment Manifest' },
  accuracy: { title: 'Georeferencing Accuracy — Floodline', heading: 'Georeferencing Accuracy Evaluation' },
  exports: { title: 'Data and Exports — Floodline', heading: 'Data Products and Provenance' },
  sitrep: { title: 'SITREP — Floodline', heading: 'Situation Report (SITREP)' },
};

export interface AppProps {
  initialZones?: PriorityZone[];
  initialMission?: MissionMetadata;
}

export function App({ initialZones = [], initialMission }: AppProps): React.ReactElement {
  const [route, setRoute] = useState<RouteId>('console');
  const [theme, setTheme] = useState<'light' | 'dark'>('light');
  const [mission, setMission] = useState<MissionMetadata | null>(initialMission ?? null);
  const [runId, setRunId] = useState<string | null>(null);
  const [status, setStatus] = useState<string>('IDLE');
  const [zones, setZones] = useState<PriorityZone[]>(initialZones);
  const [selectedZoneId, setSelectedZoneId] = useState<string | null>(
    initialZones[0]?.zone_id ?? null,
  );
  const [plan, setPlan] = useState<ResourcePlan | null>(null);
  const [trace, setTrace] = useState<AgentTraceEntry[]>([]);
  const [evaluation, setEvaluation] = useState<GeorefEvaluationReport | null>(null);
  const [helpOpen, setHelpOpen] = useState<boolean>(false);
  const [announcement, setAnnouncement] = useState<string>('');
  const headingRef = useRef<HTMLHeadingElement | null>(null);

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
  }, [theme]);

  useEffect(() => {
    document.title = ROUTE_TITLES[route].title;
  }, [route]);

  const navigate = useCallback((next: RouteId) => {
    setRoute(next);
    window.location.hash = `#${next}`;
    window.setTimeout(() => {
      headingRef.current?.focus();
    }, 0);
  }, []);

  const toggleTheme = useCallback(() => {
    setTheme((prev) => {
      const next = prev === 'dark' ? 'light' : 'dark';
      setAnnouncement(`Switched theme to ${next === 'dark' ? 'night ops' : 'survey paper'}.`);
      return next;
    });
  }, []);

  const handleRunDemo = useCallback(async () => {
    setStatus('RUNNING');
    setAnnouncement('Starting demo mission.');
    try {
      const started = await apiClient.startRun();
      setRunId(started.run_id);
      const [m, zRes, pRes, tRes, eRes] = await Promise.all([
        apiClient.getMission().catch(() => null),
        apiClient.getZones(started.run_id).catch(() => ({ zones: [] })),
        apiClient.getPlan(started.run_id).catch(() => ({ assignments: [] })),
        apiClient.getTrace(started.run_id).catch(() => ({ entries: [] })),
        apiClient.getGeorefEvaluation().catch(() => null),
      ]);
      if (m) setMission(m);
      setZones(zRes.zones);
      if (zRes.zones[0]) setSelectedZoneId(zRes.zones[0].zone_id);
      setPlan(pRes);
      setTrace(tRes.entries);
      if (eRes) setEvaluation(eRes);
      setStatus('READY');
      setAnnouncement(`Demo mission ready with ${zRes.zones.length} priority zones.`);
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Mission failed';
      setStatus('ERROR');
      setAnnouncement(`Error: ${msg}`);
    }
  }, []);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent): void => {
      const target = e.target as HTMLElement | null;
      const tag = target?.tagName?.toUpperCase() ?? '';
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || target?.isContentEditable) {
        return;
      }
      if (e.key === '?') {
        e.preventDefault();
        setHelpOpen((prev) => !prev);
        return;
      }
      if ((e.key === 'j' || e.key === 'J' || e.key === 'k' || e.key === 'K') && zones.length > 0) {
        e.preventDefault();
        const ids = zones.map((z) => z.zone_id);
        const cur = selectedZoneId ? ids.indexOf(selectedZoneId) : -1;
        const delta = e.key === 'j' || e.key === 'J' ? 1 : -1;
        const nextIdx = cur < 0 ? 0 : (cur + delta + ids.length) % ids.length;
        const nextId = ids[nextIdx] ?? null;
        if (nextId) {
          setSelectedZoneId(nextId);
          setAnnouncement(`Selected priority zone ${nextId}.`);
        }
      }
    };
    document.addEventListener('keydown', onKeyDown);
    return () => document.removeEventListener('keydown', onKeyDown);
  }, [zones, selectedZoneId]);

  const selectedZone = zones.find((z) => z.zone_id === selectedZoneId) ?? zones[0] ?? null;

  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">
        Skip to main content
      </a>

      <header className="mission-strip" role="banner">
        <div className="mission-brand">
          <span className="brand-mark">Floodline</span>
          <span className="mono">{mission?.mission_id ?? 'DEMO-ADYAR'}</span>
          <span>{mission?.area_name ?? 'Adyar South Survey Sector'}</span>
          <span className="badge badge-simulated">
            {(mission?.provenance ?? 'simulated').toUpperCase()}
          </span>
          <span className="badge" role="status" aria-live="polite">
            {status}
          </span>
        </div>

        <div className="mission-controls">
          <button type="button" className="btn btn-primary" onClick={() => void handleRunDemo()}>
            Run demo mission
          </button>
          <button
            type="button"
            className="btn"
            aria-pressed={theme === 'dark'}
            onClick={toggleTheme}
          >
            {theme === 'dark' ? 'Survey paper' : 'Night ops'}
          </button>
          <button
            type="button"
            className="btn"
            aria-expanded={helpOpen}
            onClick={() => setHelpOpen((prev) => !prev)}
          >
            Keys (?)
          </button>
        </div>
      </header>

      <div className="workspace-body">
        <aside className="left-rail" aria-label="Console navigation">
          <nav aria-label="Primary views">
            <ul className="nav-list">
              {(Object.keys(ROUTE_TITLES) as RouteId[]).map((rid) => (
                <li key={rid}>
                  <a
                    href={`#${rid}`}
                    className="nav-link"
                    aria-current={route === rid ? 'page' : undefined}
                    onClick={(e) => {
                      e.preventDefault();
                      navigate(rid);
                    }}
                  >
                    {ROUTE_TITLES[rid].title.split(' — ')[0]}
                  </a>
                </li>
              ))}
            </ul>
          </nav>
        </aside>

        <main id="main-content" className="main-content" tabIndex={-1}>
          <h1 ref={headingRef} tabIndex={-1}>
            {ROUTE_TITLES[route].heading}
          </h1>

          {route === 'console' && (
            <section aria-label="Priority zones">
              <h2>Priority Zones</h2>
              {zones.length === 0 ? (
                <p>No priority zones computed yet. Select Run demo mission to begin.</p>
              ) : (
                <ul className="zone-list">
                  {zones.map((z) => {
                    const active = z.zone_id === selectedZoneId;
                    return (
                      <li key={z.zone_id}>
                        <button
                          type="button"
                          className="zone-button"
                          aria-pressed={active}
                          onClick={() => {
                            setSelectedZoneId(z.zone_id);
                            setAnnouncement(`Selected priority zone ${z.zone_id}.`);
                          }}
                        >
                          #{z.rank} {z.zone_id} — Score {z.score.toFixed(2)}
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}

              {selectedZone && (
                <div aria-label="Selected zone details" data-testid="selected-zone-detail">
                  <h3>Selected Zone: {selectedZone.zone_id}</h3>
                  <p>Estimated exposed people: {selectedZone.exposed_people_est}</p>
                  {selectedZone.sensitivity_note && <p>{selectedZone.sensitivity_note}</p>}
                </div>
              )}
            </section>
          )}

          {route === 'plan' && (
            <section aria-label="Resource deployment manifest">
              <h2>Deployment Manifest</h2>
              <p>{plan?.assignments.length ?? 0} unit assignments loaded.</p>
            </section>
          )}

          {route === 'ledger' && (
            <section aria-label="Agent execution ledger">
              <h2>Agent Ledger</h2>
              <p>{trace.length} agent trace records loaded.</p>
            </section>
          )}

          {route === 'accuracy' && (
            <section aria-label="Georeferencing accuracy">
              <h2>Monte Carlo Evaluation (SIMULATED)</h2>
              <p>{evaluation?.verdict ?? 'Load evaluation to inspect 10 m target results.'}</p>
            </section>
          )}

          {route === 'video' && (
            <section aria-label="Annotated UAV video">
              <h2>Annotated UAV Video</h2>
              <p>{runId ? `Active run ${runId}` : 'Run the demo mission to view annotated video.'}</p>
            </section>
          )}

          {route === 'exports' && (
            <section aria-label="Data exports">
              <h2>Data Exports</h2>
              <p>GeoJSON, CSV, MP4, and WebVTT tracks are available per run.</p>
            </section>
          )}

          {route === 'sitrep' && (
            <section aria-label="Situation report">
              <h2>One-Page SITREP</h2>
              <button type="button" className="btn" onClick={() => window.print()}>
                Print SITREP
              </button>
            </section>
          )}
        </main>
      </div>

      {helpOpen && (
        <section role="dialog" aria-label="Keyboard shortcuts">
          <h2>Keyboard Shortcuts</h2>
          <p>J / K: Next or previous priority zone. ?: Toggle help.</p>
          <button type="button" className="btn" onClick={() => setHelpOpen(false)}>
            Close
          </button>
        </section>
      )}

      <div className="sr-only" aria-live="polite" aria-atomic="true">
        {announcement}
      </div>
    </div>
  );
}
