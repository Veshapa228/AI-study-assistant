// Concept diagrams under chat answers (ADR 0013). The AI describes nodes and labelled edges;
// layoutDiagram decides where they go; this file draws them as positioned HTML boxes (so
// formulas use KaTeX like everywhere else) with SVG arrows underneath. All AI text is inserted
// with textContent or the math helpers, never as HTML.

import { t } from '../i18n/index.js';
import { el, icon, setBusy } from '../utils/dom.js';
import { layoutDiagram } from '../utils/diagram-layout.js';
import { mathNode, renderMathText, typesetMath } from '../utils/math.js';
import { compileExpression, samplePoints } from '../utils/plot-expression.js';

const SVG_NS = 'http://www.w3.org/2000/svg';
const PAD = 12; // room around the diagram for arrowheads and focus rings
const PLOT = { width: 168, height: 104, inset: 6 };
const COMPACT_BELOW = 560; // px of diagram width: phones get the compact boxes
let markerCount = 0;

function svg(tag, attrs = {}) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, String(value));
  return node;
}

/**
 * A small line plot of y = fn(x), or the expression as text when it cannot be drawn.
 * @param {{fn: string, domain?: [number, number]}} node
 */
function plotView(node) {
  let points;
  try {
    points = samplePoints(compileExpression(node.fn), node.domain ?? [-5, 5]);
  } catch {
    points = [];
  }
  const values = points.map((point) => point.y).filter((y) => y !== null);
  if (!values.length) {
    return el('code', { className: 'diagram__plot-fallback', text: `y = ${node.fn}` });
  }
  const [low, high] = node.domain ?? [-5, 5];
  let yMin = Math.min(...values);
  let yMax = Math.max(...values);
  if (yMax - yMin < 1e-9) {
    yMin -= 1;
    yMax += 1;
  }
  const { width, height, inset } = PLOT;
  const sx = (x) => inset + ((x - low) / (high - low)) * (width - 2 * inset);
  const sy = (y) => height - inset - ((y - yMin) / (yMax - yMin)) * (height - 2 * inset);

  const plot = svg('svg', {
    class: 'diagram__plot',
    viewBox: `0 0 ${width} ${height}`,
    width,
    height,
    role: 'img',
    'aria-label': `y = ${node.fn}`,
  });
  if (low < 0 && high > 0) {
    plot.append(svg('line', { class: 'diagram__axis', x1: sx(0), x2: sx(0), y1: 0, y2: height }));
  }
  if (yMin < 0 && yMax > 0) {
    plot.append(svg('line', { class: 'diagram__axis', x1: 0, x2: width, y1: sy(0), y2: sy(0) }));
  }
  let d = '';
  let drawing = false;
  for (const point of points) {
    if (point.y === null) {
      drawing = false;
      continue;
    }
    d += `${drawing ? 'L' : 'M'}${sx(point.x).toFixed(1)} ${sy(point.y).toFixed(1)}`;
    drawing = true;
  }
  plot.append(svg('path', { class: 'diagram__curve', d }));
  return plot;
}

/** Plain text, or text with $...$ formulas drawn as math. */
function richText(tag, className, text) {
  const node = el(tag, { className });
  node.append(renderMathText(text));
  return node;
}

function nodeView(node) {
  const children = [];
  if (node.kind === 'formula') {
    const formula = mathNode(node.latex, true);
    formula.classList.add('diagram__formula');
    typesetMath([formula]);
    children.push(formula);
    if (node.label) children.push(richText('p', 'diagram__caption', node.label));
  } else if (node.kind === 'graph') {
    children.push(plotView(node));
    if (node.label) children.push(richText('p', 'diagram__caption', node.label));
  } else {
    children.push(richText('p', 'diagram__label', node.label));
  }
  if (node.detail) children.push(richText('p', 'diagram__detail', node.detail));
  const box = el(
    'div',
    { className: `diagram__node diagram__node--${node.kind}`, attrs: { tabindex: '0' } },
    children,
  );
  box.dataset.id = node.id;
  return box;
}

/** Plain-text name of a node, for the screen-reader list of connections. */
function nodeName(node) {
  if (node.kind === 'formula') return node.label || node.latex;
  if (node.kind === 'graph') return node.label || `y = ${node.fn}`;
  return node.label;
}

/**
 * Where an edge leaves and enters: bottom → top between layers (top → bottom when it goes
 * back up), side to side within a layer. Edges sharing a side are spread across it, ordered by
 * where they are heading so neighbouring arrows do not cross at the box.
 */
function edgeAnchors(edges, positions, routes) {
  const ports = new Map(); // "id:side" -> edge ends that use that side
  const anchors = edges.map((edge) => {
    const from = positions.get(edge.from);
    const to = positions.get(edge.to);
    let sides;
    if (to.layer > from.layer) sides = ['bottom', 'top'];
    else if (to.layer < from.layer) sides = ['top', 'bottom'];
    else sides = to.x > from.x ? ['right', 'left'] : ['left', 'right'];
    return { edge, from, to, sides, route: routes.get(edge.index) ?? [] };
  });
  for (const anchor of anchors) {
    for (const [end, id] of [anchor.edge.from, anchor.edge.to].entries()) {
      const key = `${id}:${anchor.sides[end]}`;
      if (!ports.has(key)) ports.set(key, []);
      ports.get(key).push({ anchor, end });
    }
  }
  const centre = (box) => ({ x: box.x + box.width / 2, y: box.y + box.height / 2 });
  const points = new Map();
  for (const [key, uses] of ports) {
    const side = key.slice(key.lastIndexOf(':') + 1);
    const horizontal = side === 'top' || side === 'bottom';
    const heading = ({ anchor, end }) => {
      const { route } = anchor;
      const next =
        end === 0 ? (route[0] ?? centre(anchor.to)) : (route.at(-1) ?? centre(anchor.from));
      return horizontal ? next.x : next.y;
    };
    uses.sort((a, b) => heading(a) - heading(b));
    uses.forEach((use, index) => {
      const box = use.end === 0 ? use.anchor.from : use.anchor.to;
      const spread = 0.2 + ((index + 1) / (uses.length + 1)) * 0.6; // away from the corners
      const point = horizontal
        ? { x: box.x + box.width * spread, y: side === 'top' ? box.y : box.y + box.height }
        : { x: side === 'left' ? box.x : box.x + box.width, y: box.y + box.height * spread };
      points.set(`${use.anchor.edge.index}:${use.end}`, { ...point, side });
    });
  }
  return anchors.map((anchor) => ({
    edge: anchor.edge,
    points: [
      points.get(`${anchor.edge.index}:0`),
      ...anchor.route,
      points.get(`${anchor.edge.index}:1`),
    ],
  }));
}

/**
 * A smooth path through the points. Between layers each piece leaves and arrives vertically;
 * within a layer it runs sideways. Returns the path and the middle of the first piece.
 */
function smoothPath(points) {
  const [first] = points;
  const sideways = first.side === 'left' || first.side === 'right';
  let d = `M${first.x} ${first.y}`;
  let mid = null;
  for (let index = 1; index < points.length; index += 1) {
    const a = points[index - 1];
    const b = points[index];
    let c1;
    let c2;
    if (sideways) {
      const pull = Math.max(24, Math.abs(b.x - a.x) / 2) * Math.sign(b.x - a.x || 1);
      c1 = { x: a.x + pull, y: a.y };
      c2 = { x: b.x - pull, y: b.y };
    } else {
      const pull = Math.max(16, Math.abs(b.y - a.y) / 2) * Math.sign(b.y - a.y || 1);
      c1 = { x: a.x, y: a.y + pull };
      c2 = { x: b.x, y: b.y - pull };
    }
    d += `C${c1.x} ${c1.y} ${c2.x} ${c2.y} ${b.x} ${b.y}`;
    mid ??= { x: (a.x + 3 * c1.x + 3 * c2.x + b.x) / 8, y: (a.y + 3 * c1.y + 3 * c2.y + b.y) / 8 };
  }
  return { d, mid };
}

/**
 * Draw a concept diagram. Layout happens once the boxes have a size in the page, and again
 * whenever one changes size (for example when KaTeX finishes drawing a formula).
 * @param {{title?: string, nodes: object[], edges: object[]}} diagram
 * @param {{onExpand?: () => void, large?: boolean}} [options]
 * @returns {HTMLElement}
 */
export function renderDiagram(diagram, { onExpand, large = false } = {}) {
  const nodes = diagram.nodes ?? [];
  const byId = new Map(nodes.map((node) => [node.id, node]));
  const edges = (diagram.edges ?? [])
    .filter((edge) => byId.has(edge.from) && byId.has(edge.to) && edge.from !== edge.to)
    .map((edge, index) => ({ ...edge, index }));

  markerCount += 1;
  const markerId = `diagram-arrow-${markerCount}`;
  const layer = svg('svg', { class: 'diagram__edges', 'aria-hidden': 'true' });
  const marker = svg('marker', {
    id: markerId,
    viewBox: '0 0 10 10',
    refX: 9,
    refY: 5,
    markerWidth: 7,
    markerHeight: 7,
    orient: 'auto-start-reverse',
  });
  marker.append(svg('path', { class: 'diagram__arrowhead', d: 'M0 0L10 5L0 10z' }));
  const defs = svg('defs');
  defs.append(marker);

  const boxes = nodes.map(nodeView);
  const labels = edges.map((edge) =>
    edge.label ? el('span', { className: 'diagram__edge-label', text: edge.label }) : null,
  );
  const stage = el('div', { className: 'diagram__stage is-pending' }, [layer, ...boxes, ...labels]);

  const sizer = el('div', { className: 'diagram__sizer' }, [stage]);
  const viewport = el('div', { className: 'diagram__viewport' }, [sizer]);
  let figure = null;
  let compact = false;

  let frame = 0;
  let natural = { width: 0, height: 0 };
  // Shrink a wide diagram to fit (down to a minimum scale; past that the viewport scrolls).
  // Under a chat answer it always fits the width, so nothing is cut off on a phone; the
  // full-screen view keeps the text readable and scrolls instead.
  const fit = () => {
    const available = viewport.clientWidth;
    if (!available) return;
    // Narrow screens: smaller boxes and gaps (the boxes resize, which triggers a relayout).
    const narrow = available < COMPACT_BELOW;
    if (narrow !== compact) {
      compact = narrow;
      figure?.classList.toggle('diagram--compact', compact);
      // The gaps change too, so lay out again even if no box changes size.
      if (!frame) frame = requestAnimationFrame(relayout);
    }
    if (!natural.width) return;
    const minScale = large ? (compact ? 0.75 : 0.5) : 0.3;
    const scale = Math.max(minScale, Math.min(1, available / natural.width));
    stage.style.setProperty('transform', scale < 1 ? `scale(${scale})` : 'none');
    sizer.style.setProperty('width', `${natural.width * scale}px`);
    sizer.style.setProperty('height', `${natural.height * scale}px`);
  };
  const relayout = () => {
    frame = 0;
    const sizes = boxes.map((box) => ({
      id: box.dataset.id,
      width: box.offsetWidth,
      height: box.offsetHeight,
    }));
    if (sizes.every((size) => size.width === 0)) return; // not in the page yet
    const withLabels = edges.map((edge) => ({
      ...edge,
      labelWidth: labels[edge.index] ? labels[edge.index].offsetWidth + 8 : 0,
    }));
    const { positions, routes, labelPoints, width, height } = layoutDiagram(sizes, withLabels, {
      gapX: compact ? 14 : large ? 40 : 28,
      gapY: compact ? 44 : large ? 72 : 56,
    });
    const shift = (point) => ({ ...point, x: point.x + PAD, y: point.y + PAD });
    for (const [id, position] of positions) positions.set(id, shift(position));
    for (const [index, route] of routes) routes.set(index, route.map(shift));
    for (const [index, point] of labelPoints) labelPoints.set(index, shift(point));

    natural = { width: width + 2 * PAD, height: height + 2 * PAD };
    stage.style.setProperty('width', `${natural.width}px`);
    stage.style.setProperty('height', `${natural.height}px`);
    for (const box of boxes) {
      const position = positions.get(box.dataset.id);
      box.style.setProperty('left', `${position.x}px`);
      box.style.setProperty('top', `${position.y}px`);
    }
    layer.setAttribute('width', String(natural.width));
    layer.setAttribute('height', String(natural.height));
    layer.replaceChildren(defs);
    for (const { edge, points } of edgeAnchors(edges, positions, routes)) {
      const { d, mid } = smoothPath(points);
      const path = svg('path', { class: 'diagram__edge', d, 'marker-end': `url(#${markerId})` });
      path.dataset.from = edge.from;
      path.dataset.to = edge.to;
      layer.append(path);
      const label = labels[edge.index];
      if (label) {
        const at = labelPoints.get(edge.index) ?? mid;
        label.style.setProperty('left', `${at.x}px`);
        label.style.setProperty('top', `${at.y}px`);
        label.dataset.from = edge.from;
        label.dataset.to = edge.to;
      }
    }
    fit();
    stage.classList.remove('is-pending');
  };
  const observer = new ResizeObserver((entries) => {
    if (entries.some((entry) => entry.target !== viewport)) {
      if (!frame) frame = requestAnimationFrame(relayout);
    } else {
      fit();
    }
  });
  for (const box of boxes) observer.observe(box);
  observer.observe(viewport);

  // Highlight the arrows of the box under the pointer or keyboard focus.
  const highlight = (id) => {
    for (const item of stage.querySelectorAll('[data-from]')) {
      item.classList.toggle(
        'is-active',
        Boolean(id) && (item.dataset.from === id || item.dataset.to === id),
      );
    }
    for (const box of boxes) box.classList.toggle('is-active', box.dataset.id === id);
  };
  stage.addEventListener('pointerover', (event) => {
    highlight(event.target.closest?.('.diagram__node')?.dataset.id ?? null);
  });
  stage.addEventListener('pointerleave', () => highlight(null));
  stage.addEventListener('focusin', (event) => highlight(event.target.dataset?.id ?? null));
  stage.addEventListener('focusout', () => highlight(null));

  const title = diagram.title || t('diagram.defaultTitle');
  const connections = el(
    'ul',
    { className: 'visually-hidden' },
    edges.map((edge) =>
      el('li', {
        text: [nodeName(byId.get(edge.from)), edge.label, nodeName(byId.get(edge.to))]
          .filter(Boolean)
          .join(' → '),
      }),
    ),
  );

  figure = el(
    'figure',
    { className: `diagram${large ? ' diagram--large' : ''}`, attrs: { 'aria-label': title } },
    [
      el('figcaption', { className: 'diagram__head' }, [
        el('span', { className: 'diagram__title', text: title }),
        onExpand
          ? el(
              'button',
              {
                className: 'button button--secondary button--sm diagram__expand',
                attrs: { type: 'button' },
                on: { click: onExpand },
              },
              [icon('slideshow'), el('span', { text: t('diagram.expand') })],
            )
          : null,
      ]),
      viewport,
      el('p', { className: 'visually-hidden', text: t('diagram.connections') }),
      connections,
    ],
  );
  return figure;
}

/**
 * Show a diagram in a full-screen dialog.
 * @param {{title?: string, nodes: object[], edges: object[]}} diagram
 */
export function openDiagramDialog(diagram) {
  const close = el(
    'button',
    {
      className: 'button button--secondary button--sm diagram-dialog__close',
      attrs: { type: 'button', 'aria-label': t('common.close') },
    },
    [icon('close')],
  );
  const dialog = el('dialog', { className: 'modal diagram-dialog' }, [
    close,
    renderDiagram(diagram, { large: true }),
  ]);
  close.addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', () => dialog.remove());
  // A click on the backdrop (the dialog element itself, outside its content) closes it.
  dialog.addEventListener('click', (event) => {
    if (event.target === dialog) dialog.close();
  });
  document.body.append(dialog);
  dialog.showModal();
}

/**
 * The "Visualize" control under an assistant answer: a button that becomes the diagram.
 * @param {{diagram?: object|null, load: () => Promise<object>, onError?: (error: unknown) => void}} options
 * @returns {HTMLElement}
 */
export function diagramSlot({ diagram = null, load, onError }) {
  const slot = el('div', { className: 'chat-diagram' });
  const show = (value) => {
    slot.replaceChildren(renderDiagram(value, { onExpand: () => openDiagramDialog(value) }));
  };
  if (diagram) {
    show(diagram);
    return slot;
  }
  const label = el('span', { text: t('chat.visualize') });
  const button = el(
    'button',
    {
      className: 'button button--secondary button--sm chat-diagram__button',
      attrs: { type: 'button' },
    },
    [icon('insights'), label],
  );
  button.addEventListener('click', async () => {
    setBusy(button, true);
    label.textContent = t('chat.visualizing');
    try {
      show(await load());
    } catch (error) {
      setBusy(button, false);
      label.textContent = t('chat.visualize');
      onError?.(error);
    }
  });
  slot.append(button);
  return slot;
}
