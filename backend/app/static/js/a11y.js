/**
 * Accessibility, live-region announcements, theme toggle, and keyboard
 * shortcut dispatcher (js/a11y.js).
 *
 * Supports WCAG 2.1 AA route focus management, polite screen-reader updates,
 * persistent survey-paper / night-ops theme switching, and single-key
 * operator shortcuts (J/K, Space, [/], ?) guarded against active text inputs.
 */

/**
 * Announce a status message to assistive technologies via the polite live region.
 * Clears and re-populates after a brief tick so repeated messages are spoken.
 *
 * @param {string} msg - Plain-text announcement for screen readers.
 * @returns {void}
 */
export function announce(msg) {
  const live = document.getElementById('sr-announcer');
  if (live) {
    live.textContent = '';
    window.setTimeout(() => {
      live.textContent = msg;
    }, 20);
  }
}

/**
 * Move programmatic keyboard focus to the active view's top-level heading
 * after a hash-route transition.
 *
 * @param {HTMLElement|null} headingEl - The newly rendered <h1> heading element.
 * @returns {void}
 */
export function focusRouteHeading(headingEl) {
  if (headingEl && typeof headingEl.focus === 'function') {
    headingEl.focus();
  }
}

/**
 * Initialize the Survey Paper (light) / Night Ops (dark) theme toggle and
 * synchronize with localStorage and OS prefers-color-scheme.
 *
 * @returns {void}
 */
export function initTheme() {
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

  const isCurrentlyDark = () => {
    const current = document.documentElement.getAttribute('data-theme');
    const prefersDark =
      window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
    return current === 'dark' || (!current && prefersDark);
  };

  const syncLabel = () => {
    const isDark = isCurrentlyDark();
    if (btn) {
      btn.textContent = isDark ? 'Survey paper' : 'Night ops';
      btn.setAttribute('aria-pressed', String(isDark));
    }
  };

  syncLabel();

  if (btn) {
    btn.addEventListener('click', () => {
      const next = isCurrentlyDark() ? 'light' : 'dark';
      document.documentElement.setAttribute('data-theme', next);
      try {
        window.localStorage.setItem('floodline-theme', next);
      } catch (_err) {
        // Ignore storage restrictions in private/sandboxed browsing contexts.
      }
      syncLabel();
      announce(`Switched display theme to ${next === 'dark' ? 'night ops' : 'survey paper'}.`);
    });
  }
}

/**
 * Bind global keyboard shortcuts (J/K, Space, [/], ?) and the help dialog controls.
 * Shortcuts are suppressed whenever focus is inside an editable form field.
 *
 * @param {{
 *   getState: () => Record<string, any>,
 *   onSelectZone: (zoneId: string) => void
 * }} handlers - State accessor and selection callback.
 * @returns {void}
 */
export function bindKeyboard({ getState, onSelectZone }) {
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
    if (
      tag === 'INPUT' ||
      tag === 'TEXTAREA' ||
      tag === 'SELECT' ||
      (e.target && e.target.isContentEditable)
    ) {
      return;
    }

    if (e.key === '?') {
      e.preventDefault();
      toggleHelp();
      return;
    }

    const state = getState();

    // J / K cycle forward / backward through ranked priority zones.
    if (
      (e.key === 'j' || e.key === 'J' || e.key === 'k' || e.key === 'K') &&
      state.zones.length > 0
    ) {
      e.preventDefault();
      const ids = state.zones.map((z, idx) => z.zone_id || z.id || `Z${idx + 1}`);
      const cur = ids.indexOf(state.selectedZoneId);
      const delta = e.key === 'j' || e.key === 'J' ? 1 : -1;
      const nextIdx = cur < 0 ? 0 : (cur + delta + ids.length) % ids.length;
      onSelectZone(ids[nextIdx]);
      return;
    }

    // Space / [ / ] control UAV video playback when the Video view player is mounted.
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
