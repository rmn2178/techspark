import React from 'react';
import { describe, expect, it } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { axe } from 'vitest-axe';
import { App } from '../../src/App';
import type { PriorityZone } from '../../src/api/types';

const SAMPLE_ZONES: PriorityZone[] = [
  {
    zone_id: 'Z-01',
    rank: 1,
    score: 0.91,
    centroid_lat_deg: 13.005,
    centroid_lon_deg: 80.245,
    exposed_people_est: 42,
    isolated: true,
    contributions: { exposed_people: 0.35, severity: 0.31, accessibility: 0.25 },
    sensitivity_note: 'Remains #1 unless accessibility weight drops below 0.10.',
  },
  {
    zone_id: 'Z-02',
    rank: 2,
    score: 0.74,
    centroid_lat_deg: 13.006,
    centroid_lon_deg: 80.246,
    exposed_people_est: 24,
    isolated: false,
    contributions: { exposed_people: 0.28, severity: 0.26, accessibility: 0.20 },
  },
];

describe('Floodline Field-Operations Console accessibility and interaction', () => {
  it('exposes semantic landmarks, skip link, and single h1 with zero axe violations', async () => {
    const { container } = render(<App initialZones={SAMPLE_ZONES} />);

    expect(screen.getByRole('banner')).toBeTruthy();
    expect(screen.getByRole('navigation', { name: 'Primary views' })).toBeTruthy();
    expect(screen.getByRole('main')).toBeTruthy();
    expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1);
    expect(screen.getByText('Skip to main content')).toBeTruthy();

    const results = await axe(container);
    expect(results.violations).toHaveLength(0);
  });

  it('toggles between light (survey paper) and dark (night ops) themes with zero axe violations', async () => {
    const { container } = render(<App initialZones={SAMPLE_ZONES} />);
    const toggle = screen.getByRole('button', { name: 'Night ops' });

    fireEvent.click(toggle);
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark');
    expect(screen.getByRole('button', { name: 'Survey paper' })).toBeTruthy();

    const results = await axe(container);
    expect(results.violations).toHaveLength(0);
  });

  it('supports J/K keyboard navigation across priority zones and syncs selected zone detail', () => {
    render(<App initialZones={SAMPLE_ZONES} />);

    expect(screen.getByTestId('selected-zone-detail').textContent).toContain('Z-01');

    fireEvent.keyDown(document, { key: 'j' });
    expect(screen.getByTestId('selected-zone-detail').textContent).toContain('Z-02');

    fireEvent.keyDown(document, { key: 'k' });
    expect(screen.getByTestId('selected-zone-detail').textContent).toContain('Z-01');
  });

  it('opens keyboard help on ? and ignores shortcuts when typing in an input', () => {
    render(
      <div>
        <input aria-label="Test input" />
        <App initialZones={SAMPLE_ZONES} />
      </div>,
    );

    const input = screen.getByLabelText('Test input');
    fireEvent.keyDown(input, { key: '?' });
    expect(screen.queryByRole('dialog', { name: 'Keyboard shortcuts' })).toBeNull();

    fireEvent.keyDown(document, { key: '?' });
    expect(screen.getByRole('dialog', { name: 'Keyboard shortcuts' })).toBeTruthy();
  });
});
