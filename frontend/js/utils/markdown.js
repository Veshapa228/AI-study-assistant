// Safe Markdown → DOM (ADR 0008) for AI-written notes and chat answers. Nodes are built with
// createElement/textContent only (never innerHTML), so model output can never inject HTML.
// Supported: headings, paragraphs, bullet and numbered lists, fenced code blocks, and inline
// **bold**, *italic* / _italic_, `code` and [n] citation markers.

import { el } from './dom.js';

const INLINE = /(\*\*[^*\n]+\*\*|__[^_\n]+__|`[^`\n]+`|\*[^*\s][^*\n]*\*|_[^_\s][^_\n]*_|\[\d+\])/g;
const BULLET = /^[-*+]\s+(.*)$/;
const NUMBERED = /^\d+[.)]\s+(.*)$/;
const HEADING = /^(#{1,6})\s+(.*)$/;

/**
 * Split a line into text and inline-formatted nodes.
 * @param {string} text
 * @returns {Array<Node|string>}
 */
function inline(text) {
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

  const flushParagraph = () => {
    if (paragraph.length) root.append(el('p', { className: 'md-p' }, inline(paragraph.join(' '))));
    paragraph = [];
  };
  const flushList = () => {
    if (list) root.append(list);
    list = null;
  };

  const lines = String(source ?? '')
    .replace(/\r\n?/g, '\n')
    .split('\n');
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
      root.append(el(`h${level}`, { className: 'md-heading' }, inline(text)));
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
      list.append(el('li', {}, inline((bullet || numbered)[1])));
      continue;
    }
    flushList();
    paragraph.push(line);
  }
  flushParagraph();
  flushList();
  return root;
}
