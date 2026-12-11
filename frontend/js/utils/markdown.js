// Safe Markdown → DOM (ADR 0008). Builds nodes with createElement/textContent only.
// Supported: headings (# ## ###), paragraphs, unordered lists, bold, italic, inline code,
// fenced code blocks, and [n] citation markers.

/**
 * @param {string} source
 * @returns {DocumentFragment}
 */
export function renderMarkdown(source) {
  const root = document.createDocumentFragment();
  const text = String(source ?? '').replace(/\r\n/g, '\n');
  const lines = text.split('\n');
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) {
      i += 1;
      continue;
    }
    if (line.startsWith('```')) {
      const lang = line.slice(3).trim();
      const body = [];
      i += 1;
      while (i < lines.length && !lines[i].startsWith('```')) {
        body.push(lines[i]);
        i += 1;
      }
      i += 1; // closing fence
      const pre = document.createElement('pre');
      pre.className = 'md-code';
      if (lang) pre.dataset.lang = lang;
      const code = document.createElement('code');
      code.textContent = body.join('\n');
      pre.append(code);
      root.append(pre);
      continue;
    }
    const heading = /^(#{1,3})\s+(.*)$/.exec(line);
    if (heading) {
      const level = heading[1].length;
      const el = document.createElement(`h${level}`);
      el.className = 'md-heading';
      appendInline(el, heading[2]);
      root.append(el);
      i += 1;
      continue;
    }
    if (/^[-*]\s+/.test(line)) {
      const ul = document.createElement('ul');
      ul.className = 'md-list';
      while (i < lines.length && /^[-*]\s+/.test(lines[i])) {
        const li = document.createElement('li');
        appendInline(li, lines[i].replace(/^[-*]\s+/, ''));
        ul.append(li);
        i += 1;
      }
      root.append(ul);
      continue;
    }
    const paraLines = [line];
    i += 1;
    while (
      i < lines.length &&
      lines[i].trim() &&
      !lines[i].startsWith('#') &&
      !lines[i].startsWith('```') &&
      !/^[-*]\s+/.test(lines[i])
    ) {
      paraLines.push(lines[i]);
      i += 1;
    }
    const p = document.createElement('p');
    p.className = 'md-p';
    appendInline(p, paraLines.join(' '));
    root.append(p);
  }
  return root;
}

/**
 * @param {HTMLElement} parent
 * @param {string} text
 */
function appendInline(parent, text) {
  const pattern = /(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`|\[\d+\])/g;
  let last = 0;
  let match = pattern.exec(text);
  while (match) {
    if (match.index > last) {
      parent.append(document.createTextNode(text.slice(last, match.index)));
    }
    const token = match[0];
    if (token.startsWith('**')) {
      const strong = document.createElement('strong');
      strong.textContent = token.slice(2, -2);
      parent.append(strong);
    } else if (token.startsWith('*')) {
      const em = document.createElement('em');
      em.textContent = token.slice(1, -1);
      parent.append(em);
    } else if (token.startsWith('`')) {
      const code = document.createElement('code');
      code.textContent = token.slice(1, -1);
      parent.append(code);
    } else {
      const cite = document.createElement('span');
      cite.className = 'md-cite';
      cite.textContent = token;
      parent.append(cite);
    }
    last = match.index + token.length;
    match = pattern.exec(text);
  }
  if (last < text.length) {
    parent.append(document.createTextNode(text.slice(last)));
  }
}
