// Safe Markdown → DOM (ADR 0008) for AI-written notes and chat answers. Nodes are built with
// createElement/textContent only (never innerHTML), so model output can never inject HTML.
// Supported: headings, paragraphs, bullet and numbered lists, fenced code blocks, and inline
// **bold**, *italic* / _italic_, `code`, [n] citation markers, and formulas in LaTeX
// ($...$, \(...\), $$...$$, \[...\]) drawn as math by utils/math.js.

import { el } from './dom.js';
import { extractDisplayMath, mathNode, splitMath, typesetMath } from './math.js';

// Underscore emphasis only at word edges, so snake_case_names stay plain text.
const INLINE =
  /(\*\*[^*\n]+\*\*|(?<!\w)__[^_\n]+__(?!\w)|`[^`\n]+`|\*[^*\s][^*\n]*\*|(?<!\w)_[^_\s][^_\n]*_(?!\w)|\[\d+\])/g;
const BULLET = /^[-*+]\s+(.*)$/;
const NUMBERED = /^\d+[.)]\s+(.*)$/;
const HEADING = /^(#{1,6})\s+(.*)$/;

const DISPLAY_TOKEN = /^\uE000(\d+)\uE000$/;

/**
 * Split a line into text, formulas and inline-formatted nodes. Formulas are taken out first,
 * so underscores and asterisks inside them are never read as Markdown.
 * @param {string} text
 * @param {string[]} formulas - display formulas taken out of the source
 * @returns {Array<Node|string>}
 */
function inline(text, formulas) {
  const nodes = [];
  for (const piece of splitMath(text, formulas)) {
    if (typeof piece === 'string') nodes.push(...formatted(piece));
    else nodes.push(piece.node);
  }
  return nodes;
}

/**
 * @param {string} text
 * @returns {Array<Node|string>}
 */
function formatted(text) {
  const nodes = [];
  let last = 0;
  for (const match of text.matchAll(INLINE)) {
    if (match.index > last) nodes.push(text.slice(last, match.index));
    const token = match[0];
    if (token.startsWith('**') || token.startsWith('__')) {
      nodes.push(el('strong', { text: token.slice(2, -2) }));
    } else if (token.startsWith('`')) {
      nodes.push(el('code', { text: token.slice(1, -1) }));
    } else if (token.startsWith('[')) {
      nodes.push(el('span', { className: 'md-cite', text: token }));
    } else {
      nodes.push(el('em', { text: token.slice(1, -1) }));
    }
    last = match.index + token.length;
  }
  if (last < text.length) nodes.push(text.slice(last));
  return nodes;
}

/**
 * Render Markdown into a document fragment.
 * @param {string} source
 * @param {object} [options]
 * @param {string} [options.skipTitle] - Drop a leading heading with this text (a note card
 *   already shows the title).
 * @returns {DocumentFragment}
 */
export function renderMarkdown(source, { skipTitle } = {}) {
  const root = document.createDocumentFragment();
  let paragraph = [];
  let list = null;
  let first = true;

  const { text: prepared, formulas } = extractDisplayMath(source);

  const flushParagraph = () => {
    if (paragraph.length) {
      root.append(el('p', { className: 'md-p' }, inline(paragraph.join(' '), formulas)));
    }
    paragraph = [];
  };
  const flushList = () => {
    if (list) root.append(list);
    list = null;
  };

  const lines = prepared.replace(/\r\n?/g, '\n').split('\n');
  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i].trim();
    if (!line) {
      flushParagraph();
      flushList();
      continue;
    }

    if (line.startsWith('```')) {
      flushParagraph();
      flushList();
      const lang = line.slice(3).trim();
      const body = [];
      i += 1;
      while (i < lines.length && !lines[i].trim().startsWith('```')) {
        body.push(lines[i]);
        i += 1;
      }
      const pre = el('pre', { className: 'md-code' }, [el('code', { text: body.join('\n') })]);
      if (lang) pre.dataset.lang = lang;
      root.append(pre);
      first = false;
      continue;
    }

    const display = DISPLAY_TOKEN.exec(line);
    if (display) {
      flushParagraph();
      flushList();
      root.append(mathNode(formulas[Number(display[1])] ?? '', true));
      first = false;
      continue;
    }

    const heading = HEADING.exec(line);
    if (heading) {
      flushParagraph();
      flushList();
      const text = heading[2].replace(/\s*#+$/, '');
      if (first && skipTitle && text.trim() === skipTitle.trim()) {
        first = false;
        continue;
      }
      // Pages and cards own h1/h2, so Markdown headings start at h3.
      const level = Math.min(6, heading[1].length + 2);
      root.append(el(`h${level}`, { className: 'md-heading' }, inline(text, formulas)));
      first = false;
      continue;
    }
    first = false;

    const bullet = BULLET.exec(line);
    const numbered = bullet ? null : NUMBERED.exec(line);
    if (bullet || numbered) {
      flushParagraph();
      const tag = bullet ? 'ul' : 'ol';
      if (!list || list.tagName.toLowerCase() !== tag) {
        flushList();
        list = el(tag, { className: 'md-list' });
      }
      list.append(el('li', {}, inline((bullet || numbered)[1], formulas)));
      continue;
    }
    flushList();
    paragraph.push(line);
  }
  flushParagraph();
  flushList();
  typesetMath(root);
  return root;
}
