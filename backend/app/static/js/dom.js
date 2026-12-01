/**
 * Safe DOM element builders and formatting helpers (js/dom.js).
 *
 * Strict-CSP & XSS-safe: never uses innerHTML or inline style attributes.
 * All dynamic text is assigned via textContent.
 */

/**
 * Create a DOM element with optional attributes and text content.
 *
 * @param {string} tag - HTML tag name (e.g. 'div', 'button', 'tr').
 * @param {Record<string, string|number|boolean|null|undefined>|null} [attrs] - Attribute map; nullish entries are skipped.
 * @param {string|number|null} [text] - Optional text assigned safely via textContent.
 * @returns {HTMLElement} Newly constructed DOM element.
 */
export function el(tag, attrs, text) {
  const node = document.createElement(tag);
  if (attrs) {
    for (const [k, v] of Object.entries(attrs)) {
      if (v !== undefined && v !== null) {
        node.setAttribute(k, String(v));
      }
    }
  }
  if (text !== undefined && text !== null) {
    node.textContent = String(text);
  }
  return node;
}

/**
 * Safely clear all child content from a container element.
 *
 * @param {Element|null} node - Container element to clear.
 * @returns {void}
 */
export function clear(node) {
  if (node) {
    node.textContent = '';
  }
}

/**
 * Format a numeric value with fixed decimal precision or return a fallback string.
 *
 * @param {unknown} value - Candidate numeric value.
 * @param {number} [decimals=2] - Decimal places to render.
 * @param {string} [fallback='--'] - Fallback text when value is nullish or non-finite.
 * @returns {string} Formatted numeric string or fallback.
 */
export function formatNum(value, decimals = 2, fallback = '--') {
  if (value === undefined || value === null || value === '') {
    return fallback;
  }
  const n = Number(value);
  if (!Number.isFinite(n)) {
    return fallback;
  }
  return n.toFixed(decimals);
}

/**
 * Build a status or provenance badge element.
 *
 * @param {string} label - Visible text label inside the badge.
 * @param {string} [variant=''] - Optional modifier class (e.g. 'badge-ok', 'badge-warn', 'badge-real', 'badge-simulated').
 * @returns {HTMLSpanElement} Styled badge span element.
 */
export function badge(label, variant = '') {
  const cls = variant ? `badge ${variant}` : 'badge';
  return el('span', { class: cls }, label);
}
