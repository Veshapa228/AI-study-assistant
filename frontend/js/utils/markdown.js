// A small Markdown renderer for AI-written notes. It builds DOM nodes with textContent only
// (never innerHTML), so model output can never inject HTML. Supported: headings, bullet and
// numbered lists, paragraphs, and inline **bold**, *italic* / _italic_ and `code`.

import { el } from './dom.js';

const INLINE = /(\*\*[^*\n]+\*\*|__[^_\n]+__|`[^`\n]+`|\*[^*\s][^*\n]*\*|_[^_\s][^_\n]*_)/g;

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
    } else {
      nodes.push(el('em', { text: token.slice(1, -1) }));
    }
    last = match.index + token.length;
  }
  if (last < text.length) nodes.push(text.slice(last));
  return nodes;
}

/**
 * Render Markdown into a list of block elements.
 * @param {string} markdown
 * @param {object} [options]
 * @param {string} [options.skipTitle] - Drop a leading heading with this text (the card already
 *   shows the title).
 * @returns {HTMLElement[]}
 */
export function renderMarkdown(markdown, { skipTitle } = {}) {
  const blocks = [];
  let paragraph = [];
  let list = null;

  const flushParagraph = () => {
    if (paragraph.length) blocks.push(el('p', {}, inline(paragraph.join(' '))));
    paragraph = [];
  };
  const flushList = () => {
    if (list) blocks.push(list);
    list = null;
  };

  const lines = markdown.replace(/\r\n?/g, '\n').split('\n');
  let first = true;
  for (const raw of lines) {
    const line = raw.trim();
    if (!line) {
      flushParagraph();
      flushList();
      continue;
    }
    const heading = /^(#{1,6})\s+(.*)$/.exec(line);
    if (heading) {
      flushParagraph();
      flushList();
      const text = heading[2].replace(/\s*#+$/, '');
      if (first && skipTitle && text.trim() === skipTitle.trim()) {
        first = false;
        continue;
      }
      // Card titles are h2, so note headings start at h3.
      const level = Math.min(6, heading[1].length + 2);
      blocks.push(el(`h${level}`, { className: 'md-heading' }, inline(text)));
      first = false;
      continue;
    }
    first = false;
    const bullet = /^[-*+]\s+(.*)$/.exec(line);
    const numbered = /^\d+[.)]\s+(.*)$/.exec(line);
    if (bullet || numbered) {
      flushParagraph();
      const tag = bullet ? 'ul' : 'ol';
      if (!list || list.tagName.toLowerCase() !== tag) {
        flushList();
        list = el(tag);
      }
      list.append(el('li', {}, inline((bullet || numbered)[1])));
      continue;
    }
    flushList();
    paragraph.push(line);
  }
  flushParagraph();
  flushList();
  return blocks;
}
