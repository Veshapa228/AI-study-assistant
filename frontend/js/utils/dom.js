// Safe DOM construction helpers. Text is always set with textContent, never innerHTML,
// so user-controlled or AI-generated content can never be interpreted as HTML.

const SVG_NS = 'http://www.w3.org/2000/svg';
const ICON_SPRITE = '/assets/icons.svg';

/**
 * Create an element.
 * @param {string} tag - Element name, e.g. 'div'.
 * @param {object} [options]
 * @param {string} [options.className]
 * @param {string} [options.text] - Text content (inserted as plain text).
 * @param {Record<string, string>} [options.attrs] - Attributes, e.g. { href: '/', 'aria-label': 'Home' }.
 * @param {Record<string, EventListener>} [options.on] - Event listeners, e.g. { click: handler }.
 * @param {Array<Node|string|null|undefined|false>} [children] - Child nodes; strings become text.
 * @returns {HTMLElement}
 */
export function el(tag, { className, text, attrs = {}, on = {} } = {}, children = []) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  for (const [name, value] of Object.entries(attrs)) element.setAttribute(name, value);
  for (const [type, listener] of Object.entries(on)) element.addEventListener(type, listener);
  for (const child of children) {
    if (child === null || child === undefined || child === false) continue;
    element.append(child);
  }
  return element;
}

/**
 * Create a decorative icon from the SVG sprite. Icons are hidden from screen readers:
 * the surrounding button or link must have its own text or aria-label.
 * @param {string} name - Symbol id in assets/icons.svg, e.g. 'dashboard' or 'dashboard-fill'.
 * @param {string} [extraClass]
 * @returns {SVGSVGElement}
 */
export function icon(name, extraClass = '') {
  const svg = document.createElementNS(SVG_NS, 'svg');
  svg.setAttribute('class', `icon ${extraClass}`.trim());
  svg.setAttribute('aria-hidden', 'true');
  svg.setAttribute('focusable', 'false');
  const use = document.createElementNS(SVG_NS, 'use');
  use.setAttribute('href', `${ICON_SPRITE}#${name}`);
  svg.append(use);
  return svg;
}
