// Formulas in AI-written text: LaTeX between $...$ / \(...\) (inline) or $$...$$ / \[...\]
// (display) is drawn as real math with KaTeX (frontend/vendor/katex). KaTeX loads the first time
// a formula appears; until then, and if a formula cannot be parsed, its LaTeX source is shown.
// KaTeX builds DOM nodes itself (no innerHTML of our text) and runs with trust: false, so
// commands such as \href or \htmlId are refused.

import { el } from './dom.js';

const KATEX_BASE = '/vendor/katex';

// Inline: \( ... \) or $ ... $ where the opening $ is followed and the closing $ preceded by a
// non-space, and the closing $ is not followed by a digit (so "$5 and $10" stays text).
const INLINE_MATH = /\\\((.+?)\\\)|(?<![\\$])\$(?!\s)([^$\n]*?[^\s\\$])\$(?![\d$])/g;
// Display: $$ ... $$ or \[ ... \], possibly over several lines.
const DISPLAY_MATH = /\$\$([\s\S]+?)\$\$|\\\[([\s\S]+?)\\\]/g;

let katexPromise = null;

function loadKatex() {
  if (window.katex) return Promise.resolve(window.katex);
  if (!katexPromise) {
    katexPromise = new Promise((resolve, reject) => {
      document.head.append(
        el('link', { attrs: { rel: 'stylesheet', href: `${KATEX_BASE}/katex.min.css` } }),
      );
      const script = el('script', { attrs: { src: `${KATEX_BASE}/katex.min.js` } });
      script.addEventListener('load', () => resolve(window.katex));
      script.addEventListener('error', () => {
        katexPromise = null;
        reject(new Error('KaTeX failed to load'));
      });
      document.head.append(script);
    });
  }
  return katexPromise;
}

/**
 * A placeholder for one formula; it shows the LaTeX until KaTeX has drawn it.
 * @param {string} tex
 * @param {boolean} display
 * @returns {HTMLElement}
 */
export function mathNode(tex, display) {
  const node = el(display ? 'div' : 'span', {
    className: display ? 'md-math md-math--display' : 'md-math',
    text: tex,
  });
  node.dataset.tex = tex.trim();
  if (display) node.dataset.display = 'true';
  return node;
}

/**
 * Draw every formula placeholder inside `root` (or the given nodes).
 * @param {ParentNode | Iterable<HTMLElement>} target
 */
export function typesetMath(target) {
  const nodes =
    'querySelectorAll' in target
      ? [...target.querySelectorAll('.md-math[data-tex]:not([data-done])')]
      : [...target];
  if (!nodes.length) return;
  loadKatex()
    .then((katex) => {
      for (const node of nodes) {
        if (node.dataset.done) continue;
        try {
          katex.render(node.dataset.tex, node, {
            displayMode: node.dataset.display === 'true',
            throwOnError: false,
            trust: false,
            strict: 'ignore',
            output: 'htmlAndMathml',
          });
          node.dataset.done = 'true';
        } catch {
          // Keep the LaTeX text when a formula cannot be drawn.
        }
      }
    })
    .catch(() => {
      // Offline or blocked: the LaTeX source stays readable.
    });
}

/**
 * Pull display formulas out of Markdown before it is split into lines, so a formula over
 * several lines stays in one piece and its symbols are never read as Markdown.
 * Code fences are left untouched.
 * @param {string} source
 * @returns {{ text: string, formulas: string[] }}
 */
export function extractDisplayMath(source) {
  const formulas = [];
  const parts = String(source ?? '').split(/(```[\s\S]*?(?:```|$))/);
  const text = parts
    .map((part, index) =>
      index % 2 === 1
        ? part
        : part.replace(DISPLAY_MATH, (_match, dollars, brackets) => {
            formulas.push(dollars ?? brackets);
            return `\uE000${formulas.length - 1}\uE000`; // private-use marker, never in real text
          }),
    )
    .join('');
  return { text, formulas };
}

const TOKEN = /\uE000(\d+)\uE000/g;

/**
 * Split text into plain strings and formula nodes. Display formulas taken out by
 * extractDisplayMath appear as tokens and are passed in `formulas`.
 * @param {string} text
 * @param {string[]} [formulas]
 * @returns {Array<string | {node: HTMLElement}>}
 */
export function splitMath(text, formulas = []) {
  const pieces = [];
  let last = 0;
  const combined = new RegExp(`${TOKEN.source}|${INLINE_MATH.source}`, 'g');
  for (const match of text.matchAll(combined)) {
    if (match.index > last) pieces.push(text.slice(last, match.index));
    if (match[1] !== undefined) {
      pieces.push({ node: mathNode(formulas[Number(match[1])] ?? '', true) });
    } else {
      pieces.push({ node: mathNode(match[2] ?? match[3], false) });
    }
    last = match.index + match[0].length;
  }
  if (last < text.length) pieces.push(text.slice(last));
  return pieces;
}

// Plain-text notation the AI sometimes writes instead of LaTeX: x^(k), a_ij, x_i^(k+1), x^2.
const PLAIN_TOKEN =
  /(?<![\w\\$])[A-Za-zͰ-Ͽ](?:[_^](?:\([^()\s]{1,12}\)|\{[^{}\s]{1,12}\}|[A-Za-z0-9]{1,3}))+(?![\w(])/g;

/**
 * Turn plain notation into LaTeX: ^(k-1) becomes ^{(k-1)}, _ij becomes _{ij}.
 * @param {string} text
 */
export function plainToLatex(text) {
  return String(text)
    .replace(/−/g, '-')
    .replace(/\^\(([^()]*)\)/g, '^{($1)}')
    .replace(/_\(([^()]*)\)/g, '_{$1}')
    .replace(/([_^])([A-Za-z0-9]{2,3})(?![A-Za-z0-9])/g, '$1{$2}');
}

/**
 * Wrap plain-text formulas in $...$ so they are drawn as math. Text that already has LaTeX
 * is left alone. A short string that is all formula (no real words) becomes one formula;
 * otherwise only tokens such as x^(k) or a_ij inside a sentence are converted.
 * @param {string} text
 */
export function wrapPlainMath(text) {
  const value = String(text ?? '');
  if (!/[_^]/.test(value) || hasMath(value)) return value;
  const allFormula =
    value.length <= 120 &&
    /[=<>≤≥]/.test(value) &&
    !/[A-Za-z]{4,}/.test(value) &&
    !/[Ⴀ-ჿ]/.test(value);
  if (allFormula) return `$${plainToLatex(value.trim())}$`;
  return value.replace(PLAIN_TOKEN, (token) => `$${plainToLatex(token)}$`);
}

/**
 * Plain text with formulas drawn as math (flashcards, quiz questions and answers).
 * @param {string} text
 * @returns {DocumentFragment}
 */
export function renderMathText(text) {
  const { text: withTokens, formulas } = extractDisplayMath(wrapPlainMath(text));
  const fragment = document.createDocumentFragment();
  const nodes = [];
  for (const piece of splitMath(withTokens, formulas)) {
    if (typeof piece === 'string') {
      fragment.append(piece);
    } else {
      fragment.append(piece.node);
      nodes.push(piece.node);
    }
  }
  typesetMath(nodes);
  return fragment;
}

/**
 * True when the text contains a formula (used to keep the plain-text path for most strings).
 * @param {string} text
 */
export function hasMath(text) {
  const value = String(text ?? '');
  DISPLAY_MATH.lastIndex = 0;
  INLINE_MATH.lastIndex = 0;
  return DISPLAY_MATH.test(value) || INLINE_MATH.test(value);
}
