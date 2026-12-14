// Layout for concept diagrams (ADR 0013): the AI says which ideas connect, this code decides
// where they go. A small layered ("Sugiyama-style") layout, top to bottom:
//   1. ignore edges that would close a cycle, so the graph has a direction;
//   2. give every node a layer: one below the deepest node pointing at it;
//   3. split arrows that skip layers with invisible waypoints, so they run between boxes
//      instead of through them;
//   4. reorder each layer a few times by the average position of its neighbours, which
//      removes most crossing arrows;
//   5. place layers as centred rows, then pull nodes towards their parents where there is room.
// Pure functions without DOM access, so the layout can be tested and reused for any size.

/**
 * @typedef {{id: string, width: number, height: number}} LayoutNode
 * @typedef {{from: string, to: string, labelWidth?: number}} LayoutEdge
 * @typedef {{x: number, y: number, width: number, height: number, layer: number}} Placed
 * @typedef {{from: string, to: string, index: number, reversed: boolean}} DirectedEdge
 */

const WAYPOINT_WIDTH = 8;
const WAYPOINT_HEIGHT = 20;

/**
 * Edges in a direction that follows the layers; an edge that would close a cycle is reversed
 * for layout purposes (it is still drawn in its real direction).
 * @param {string[]} ids
 * @param {Array<LayoutEdge & {index: number}>} edges
 * @returns {DirectedEdge[]}
 */
function acyclicEdges(ids, edges) {
  const outgoing = new Map(ids.map((id) => [id, []]));
  for (const edge of edges) outgoing.get(edge.from)?.push(edge);
  const state = new Map(); // 1 = on the current path, 2 = finished
  const result = [];
  const visit = (id) => {
    state.set(id, 1);
    for (const edge of outgoing.get(id) ?? []) {
      const seen = state.get(edge.to);
      if (seen === 1) {
        result.push({ from: edge.to, to: edge.from, index: edge.index, reversed: true });
        continue;
      }
      result.push({ from: edge.from, to: edge.to, index: edge.index, reversed: false });
      if (!seen) visit(edge.to);
    }
    state.set(id, 2);
  };
  for (const id of ids) if (!state.has(id)) visit(id);
  return result;
}

/**
 * @param {string[]} ids
 * @param {DirectedEdge[]} edges - acyclic
 * @returns {Map<string, number>}
 */
function assignLayers(ids, edges) {
  const incoming = new Map(ids.map((id) => [id, []]));
  for (const edge of edges) incoming.get(edge.to)?.push(edge.from);
  const layers = new Map();
  const layerOf = (id, guard = 0) => {
    if (layers.has(id)) return layers.get(id);
    if (guard > ids.length) return 0;
    const parents = incoming.get(id) ?? [];
    const layer = parents.length
      ? Math.max(...parents.map((parent) => layerOf(parent, guard + 1))) + 1
      : 0;
    layers.set(id, layer);
    return layer;
  };
  for (const id of ids) layerOf(id);
  return layers;
}

/**
 * Order nodes within each layer to reduce crossings (barycentre heuristic, a few sweeps).
 * @param {string[]} ids - starting order (the order the AI listed them, then waypoints)
 * @param {Map<string, number>} layers
 * @param {Array<{from: string, to: string}>} links - between neighbouring layers only
 * @returns {string[][]}
 */
function orderLayers(ids, layers, links) {
  const count = Math.max(0, ...layers.values()) + 1;
  /** @type {string[][]} */
  const rows = Array.from({ length: count }, () => []);
  for (const id of ids) rows[layers.get(id)].push(id);

  const up = new Map(ids.map((id) => [id, []]));
  const down = new Map(ids.map((id) => [id, []]));
  for (const link of links) {
    down.get(link.from).push(link.to);
    up.get(link.to).push(link.from);
  }

  const reorder = (row, neighbours, reference) => {
    const position = new Map(reference.map((id, index) => [id, index]));
    const score = new Map(
      row.map((id, index) => {
        const linked = neighbours.get(id).filter((other) => position.has(other));
        if (!linked.length) return [id, index];
        return [id, linked.reduce((sum, other) => sum + position.get(other), 0) / linked.length];
      }),
    );
    // Stable: equal scores keep their current order.
    return row
      .map((id, index) => ({ id, index }))
      .sort((a, b) => score.get(a.id) - score.get(b.id) || a.index - b.index)
      .map((item) => item.id);
  };

  for (let sweep = 0; sweep < 4; sweep += 1) {
    for (let layer = 1; layer < count; layer += 1) {
      rows[layer] = reorder(rows[layer], up, rows[layer - 1]);
    }
    for (let layer = count - 2; layer >= 0; layer -= 1) {
      rows[layer] = reorder(rows[layer], down, rows[layer + 1]);
    }
  }
  return rows;
}

/**
 * Lay out a diagram.
 * @param {LayoutNode[]} nodes
 * @param {LayoutEdge[]} edges
 * @param {{gapX?: number, gapY?: number}} [options]
 * @returns {{
 *   positions: Map<string, Placed>,
 *   routes: Map<number, Array<{x: number, y: number}>>,
 *   labelPoints: Map<number, {x: number, y: number}>,
 *   width: number,
 *   height: number,
 * }} routes: for each edge (by its index in `edges`) the waypoints between its two boxes, in
 *   the edge's real direction; empty for edges between neighbouring layers. labelPoints: where
 *   the label of an edge with waypoints goes (the room reserved for it).
 */
export function layoutDiagram(nodes, edges, { gapX = 28, gapY = 56 } = {}) {
  const ids = nodes.map((node) => node.id);
  /** @type {Map<string, {width: number, height: number}>} */
  const size = new Map(nodes.map((node) => [node.id, node]));
  const known = new Set(ids);
  const usable = edges
    .map((edge, index) => ({ ...edge, index }))
    .filter((edge) => known.has(edge.from) && known.has(edge.to) && edge.from !== edge.to);
  const directed = acyclicEdges(ids, usable);
  const layers = assignLayers(ids, directed);

  // Waypoints for edges that skip layers. The middle one is as wide as the edge's label, so
  // the label gets its own room in that row.
  const all = [...ids];
  const links = [];
  /** @type {Map<number, {edge: DirectedEdge, points: string[], middleId: string}>} */
  const chains = new Map();
  for (const edge of directed) {
    const span = layers.get(edge.to) - layers.get(edge.from);
    if (span <= 1) {
      links.push(edge);
      continue;
    }
    const points = [];
    const middle = Math.floor(span / 2);
    const labelWidth = usable.find((item) => item.index === edge.index)?.labelWidth ?? 0;
    let previous = edge.from;
    for (let step = 1; step < span; step += 1) {
      const id = `\u0000${edge.index}:${step}`;
      size.set(id, {
        width: step === middle ? Math.max(WAYPOINT_WIDTH, labelWidth) : WAYPOINT_WIDTH,
        height: WAYPOINT_HEIGHT,
      });
      layers.set(id, layers.get(edge.from) + step);
      all.push(id);
      links.push({ from: previous, to: id });
      points.push(id);
      previous = id;
    }
    links.push({ from: previous, to: edge.to });
    chains.set(edge.index, { edge, points, middleId: points[middle - 1] });
  }

  const rows = orderLayers(all, layers, links);
  const rowWidth = (row) =>
    row.reduce((sum, id) => sum + size.get(id).width, 0) + gapX * Math.max(0, row.length - 1);
  const width = Math.max(0, ...rows.map(rowWidth));

  /** @type {Map<string, Placed>} */
  const placed = new Map();
  let y = 0;
  rows.forEach((row, layer) => {
    const height = Math.max(0, ...row.map((id) => size.get(id).height));
    let x = (width - rowWidth(row)) / 2;
    for (const id of row) {
      const node = size.get(id);
      placed.set(id, {
        x,
        y: y + (height - node.height) / 2,
        width: node.width,
        height: node.height,
        layer,
      });
      x += node.width + gapX;
    }
    y += height + gapY;
  });

  // Pull each node towards the middle of its parents, without overlapping its neighbours or
  // leaving the diagram. Rows stay in the order chosen above.
  const parents = new Map(all.map((id) => [id, []]));
  for (const link of links) parents.get(link.to).push(link.from);
  for (let layer = 1; layer < rows.length; layer += 1) {
    const row = rows[layer];
    row.forEach((id, index) => {
      const box = placed.get(id);
      const linked = parents.get(id).map((parent) => placed.get(parent));
      if (!linked.length) return;
      const target =
        linked.reduce((sum, parent) => sum + parent.x + parent.width / 2, 0) / linked.length -
        box.width / 2;
      const previous = index > 0 ? placed.get(row[index - 1]) : null;
      const next = index < row.length - 1 ? placed.get(row[index + 1]) : null;
      const min = previous ? previous.x + previous.width + gapX : 0;
      const max = next ? next.x - gapX - box.width : width - box.width;
      if (min <= max) box.x = Math.min(Math.max(target, min), max);
    });
  }

  const positions = new Map(ids.map((id) => [id, placed.get(id)]));
  const centre = (id) => {
    const box = placed.get(id);
    return { x: box.x + box.width / 2, y: box.y + box.height / 2 };
  };
  const routes = new Map(usable.map((edge) => [edge.index, []]));
  const labelPoints = new Map();
  for (const [index, { edge, points, middleId }] of chains) {
    const centres = points.map(centre);
    routes.set(index, edge.reversed ? centres.reverse() : centres);
    labelPoints.set(index, centre(middleId));
  }
  return { positions, routes, labelPoints, width, height: Math.max(0, y - gapY) };
}
