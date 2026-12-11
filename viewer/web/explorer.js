/* RepoShard graph explorer: renders a shard's nodes and edges on canvas.
 * Same zero-network contract as the viewer: everything runs in this page. */
import { parseEnvelope } from './envelope.js';

const NODE_CAP = 1200;
const EDGE_CAP = 4000;

const LABEL_COLORS = {
  File: '#5b9bd5', Module: '#3aa89a', PublicAPI: '#6fbf5a',
  Symbol: '#e0954a', Test: '#a578c8', Commit: '#c86a6a',
};
const FALLBACK_COLOR = '#8a919e';

const EDGE_COLORS = {
  CALLS: 'rgba(224,149,74,0.35)', IMPORTS: 'rgba(91,155,213,0.30)',
  TESTED_BY: 'rgba(165,120,200,0.35)', DEFINED_IN: 'rgba(120,130,145,0.20)',
  EXPOSES: 'rgba(111,191,90,0.28)', CO_CHANGED_WITH: 'rgba(198,106,106,0.35)',
};

function rowsOf(envelopeText) {
  const parsed = parseEnvelope(envelopeText);
  return parsed.rows ?? parsed;
}

export function extractGraph(db) {
  const nodes = rowsOf(db.execute(
    `MATCH (n) RETURN id(n) AS id, labels(n) AS labels, properties(n) AS props LIMIT ${NODE_CAP + 1}`
  ));
  const truncatedNodes = nodes.length > NODE_CAP;
  const kept = nodes.slice(0, NODE_CAP);
  const keptIds = new Set(kept.map((r) => r.id));
  const edges = rowsOf(db.execute(
    `MATCH (a)-[r]->(b) RETURN id(a) AS src, id(b) AS dst, type(r) AS type LIMIT ${EDGE_CAP}`
  )).filter((e) => keptIds.has(e.src) && keptIds.has(e.dst));
  return {
    nodes: kept.map((r) => {
      const label = (r.labels && r.labels[0]) || 'Node';
      const props = r.props || {};
      return {
        id: r.id, label, props,
        name: props.name || props.path || props.id || `${label} ${r.id}`,
        degree: 0,
      };
    }),
    edges,
    truncated: truncatedNodes,
  };
}

/* --- force-directed layout: spring edges + pairwise repulsion ---------- */
export function layout(graph, width, height, iterations) {
  const nodes = graph.nodes;
  const byId = new Map(nodes.map((n, i) => [n.id, i]));
  const cx = width / 2;
  const cy = height / 2;
  nodes.forEach((n, i) => {
    const angle = (i / nodes.length) * Math.PI * 2;
    n.x = cx + Math.cos(angle) * Math.min(width, height) * 0.35 + (Math.random() - 0.5) * 8;
    n.y = cy + Math.sin(angle) * Math.min(width, height) * 0.35 + (Math.random() - 0.5) * 8;
    n.vx = 0; n.vy = 0;
  });
  const adj = edgesIndexed(graph, byId);
  const k = Math.sqrt((width * height) / Math.max(nodes.length, 1)) * 1.15;
  let temperature = Math.min(width, height) * 0.12;
  const cooling = temperature / iterations;

  for (let iter = 0; iter < iterations; iter++) {
    // repulsion (naive O(n^2) — acceptable to the node cap)
    for (let i = 0; i < nodes.length; i++) {
      const a = nodes[i];
      let fx = 0; let fy = 0;
      for (let j = 0; j < nodes.length; j++) {
        if (i === j) continue;
        const b = nodes[j];
        let dx = a.x - b.x; let dy = a.y - b.y;
        let d2 = dx * dx + dy * dy;
        if (d2 < 0.01) { dx = (Math.random() - 0.5); dy = (Math.random() - 0.5); d2 = 1; }
        const force = (k * k) / d2;
        const d = Math.sqrt(d2);
        fx += (dx / d) * force;
        fy += (dy / d) * force;
      }
      a.vx = fx; a.vy = fy;
    }
    // springs
    for (const [ai, bi] of adj) {
      const a = nodes[ai]; const b = nodes[bi];
      const dx = b.x - a.x; const dy = b.y - a.y;
      const d = Math.max(Math.sqrt(dx * dx + dy * dy), 0.01);
      const force = (d * d) / k;
      const ux = (dx / d) * force; const uy = (dy / d) * force;
      a.vx += ux; a.vy += uy;
      b.vx -= ux; b.vy -= uy;
    }
    // gravity toward centre keeps the layout compact
    for (const n of nodes) {
      n.vx += (cx - n.x) * 0.012;
      n.vy += (cy - n.y) * 0.012;
    }
    for (const n of nodes) {
      const speed = Math.max(Math.sqrt(n.vx * n.vx + n.vy * n.vy), 0.01);
      const step = Math.min(speed, temperature);
      n.x += (n.vx / speed) * step;
      n.y += (n.vy / speed) * step;
    }
    temperature -= cooling;
  }
  return graph;
}

function edgesIndexed(graph, byId) {
  const seen = new Set();
  const adj = [];
  for (const e of graph.edges) {
    const key = e.src < e.dst ? `${e.src}:${e.dst}` : `${e.dst}:${e.src}`;
    if (seen.has(key)) continue;
    seen.add(key);
    adj.push([byId.get(e.src), byId.get(e.dst)]);
    graph.nodes[byId.get(e.src)].degree += 1;
    graph.nodes[byId.get(e.dst)].degree += 1;
  }
  return adj;
}

/* --- canvas renderer with pan/zoom/select ------------------------------ */
export class Explorer {
  constructor(canvas, detailEl) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    this.detailEl = detailEl;
    this.offset = { x: 0, y: 0 };
    this.scale = 1;
    this.selected = null;
    this.hover = null;
    this.searchTerm = '';
    this.graph = null;
    this._bindEvents();
  }

  setGraph(graph) {
    this.graph = graph;
    this.byId = new Map(graph.nodes.map((n) => [n.id, n]));
    this.selected = null;
    this.fitView();
    this.draw();
  }

  fitView() {
    if (!this.graph || !this.graph.nodes.length) return;
    const xs = this.graph.nodes.map((n) => n.x);
    const ys = this.graph.nodes.map((n) => n.y);
    const minX = Math.min(...xs); const maxX = Math.max(...xs);
    const minY = Math.min(...ys); const maxY = Math.max(...ys);
    const w = Math.max(maxX - minX, 1); const h = Math.max(maxY - minY, 1);
    this.scale = Math.min(this.canvas.width / w, this.canvas.height / h) * 0.85;
    this.offset.x = this.canvas.width / 2 - ((minX + maxX) / 2) * this.scale;
    this.offset.y = this.canvas.height / 2 - ((minY + maxY) / 2) * this.scale;
  }

  toScreen(n) {
    return { x: n.x * this.scale + this.offset.x, y: n.y * this.scale + this.offset.y };
  }

  nodeAt(px, py) {
    if (!this.graph) return null;
    let best = null; let bestD = 14 / this.scale + 4;
    for (const n of this.graph.nodes) {
      const s = this.toScreen(n);
      const d = Math.sqrt((s.x - px) ** 2 + (s.y - py) ** 2);
      if (d < bestD * this.scale ** 0.5 + 6) { best = n; bestD = d; }
    }
    return best;
  }

  neighborsOf(node) {
    const ids = new Set([node.id]);
    for (const e of this.graph.edges) {
      if (e.src === node.id) ids.add(e.dst);
      if (e.dst === node.id) ids.add(e.src);
    }
    return ids;
  }

  draw() {
    const { ctx, canvas } = this;
    ctx.fillStyle = '#16181d';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    if (!this.graph) return;
    const focus = this.selected ? this.neighborsOf(this.selected) : null;
    const term = this.searchTerm.toLowerCase();

    for (const e of this.graph.edges) {
      const a = this.byId.get(e.src);
      const b = this.byId.get(e.dst);
      if (!a || !b) continue;
      const sa = this.toScreen(a); const sb = this.toScreen(b);
      ctx.strokeStyle = EDGE_COLORS[e.type] || 'rgba(140,148,160,0.18)';
      if (focus && !(focus.has(e.src) && focus.has(e.dst))) {
        ctx.strokeStyle = 'rgba(90,96,106,0.07)';
      }
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(sa.x, sa.y);
      ctx.lineTo(sb.x, sb.y);
      ctx.stroke();
    }
    for (const n of this.graph.nodes) {
      const s = this.toScreen(n);
      const r = Math.min(3 + n.degree * 0.6, 14) * Math.sqrt(this.scale) + 1.5;
      let color = LABEL_COLORS[n.label] || FALLBACK_COLOR;
      let alpha = 1;
      if (focus && !focus.has(n.id)) alpha = 0.16;
      const matches = term && n.name.toLowerCase().includes(term);
      ctx.globalAlpha = alpha;
      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.arc(s.x, s.y, r, 0, Math.PI * 2);
      ctx.fill();
      if (matches) {
        ctx.strokeStyle = '#ffd75a';
        ctx.lineWidth = 2;
        ctx.stroke();
      }
      if (n === this.selected) {
        ctx.strokeStyle = '#ffffff';
        ctx.lineWidth = 2;
        ctx.stroke();
      }
      ctx.globalAlpha = 1;
    }
    // labels: the top-degree nodes only (cap), plus selection and search hits
    ctx.font = '11px system-ui, sans-serif';
    const topDegree = [...this.graph.nodes].sort((a, b) => b.degree - a.degree).slice(0, 14);
    const labelNodes = new Set(topDegree);
    if (this.selected) labelNodes.add(this.selected);
    for (const n of this.graph.nodes) {
      if (term && n.name.toLowerCase().includes(term)) labelNodes.add(n);
    }
    for (const n of labelNodes) {
      if (focus && !focus.has(n.id)) continue;
      const s = this.toScreen(n);
      const short = n.name.length > 42 ? '…' + n.name.slice(-40) : n.name;
      const w = ctx.measureText(short).width;
      ctx.fillStyle = 'rgba(16,18,22,0.75)';
      ctx.fillRect(s.x + 6, s.y - 6, w + 4, 13);
      ctx.fillStyle = 'rgba(222,227,235,0.95)';
      ctx.fillText(short, s.x + 8, s.y + 4);
    }
  }

  describe(node) {
    if (!node) { this.detailEl.textContent = ''; return; }
    const lines = [`${node.label}: ${node.name}`, ''];
    for (const [key, value] of Object.entries(node.props)) {
      const text = typeof value === 'string' ? value : JSON.stringify(value);
      lines.push(`${key}: ${text.length > 200 ? text.slice(0, 200) + '…' : text}`);
    }
    lines.push('', `degree: ${node.degree}`, 'click empty space to clear selection');
    this.detailEl.textContent = lines.join('\n');
  }

  _bindEvents() {
    const canvas = this.canvas;
    let drag = null;
    canvas.addEventListener('mousedown', (ev) => {
      drag = { x: ev.offsetX, y: ev.offsetY, ox: this.offset.x, oy: this.offset.y, moved: false };
    });
    canvas.addEventListener('mousemove', (ev) => {
      if (drag) {
        const dx = ev.offsetX - drag.x; const dy = ev.offsetY - drag.y;
        if (Math.abs(dx) + Math.abs(dy) > 3) drag.moved = true;
        this.offset.x = drag.ox + dx; this.offset.y = drag.oy + dy;
        this.draw();
      } else {
        const n = this.nodeAt(ev.offsetX, ev.offsetY);
        if (n !== this.hover) { this.hover = n; canvas.style.cursor = n ? 'pointer' : 'grab'; }
      }
    });
    canvas.addEventListener('mouseup', (ev) => {
      const wasDrag = drag && drag.moved;
      drag = null;
      if (!wasDrag) {
        const n = this.nodeAt(ev.offsetX, ev.offsetY);
        this.selected = n;
        this.describe(n);
        this.draw();
      }
    });
    canvas.addEventListener('wheel', (ev) => {
      ev.preventDefault();
      const factor = ev.deltaY < 0 ? 1.15 : 1 / 1.15;
      const mx = ev.offsetX; const my = ev.offsetY;
      const wx = (mx - this.offset.x) / this.scale;
      const wy = (my - this.offset.y) / this.scale;
      this.scale = Math.min(Math.max(this.scale * factor, 0.02), 40);
      this.offset.x = mx - wx * this.scale;
      this.offset.y = my - wy * this.scale;
      this.draw();
    }, { passive: false });
  }
}

export function mountExplorer(db) {
  const canvas = document.getElementById('graph');
  const detail = document.getElementById('detail');
  const status = document.getElementById('graph-status');
  if (!canvas || !detail) return;
  const graph = extractGraph(db);
  layout(graph, canvas.width, canvas.height, 220);
  const explorer = new Explorer(canvas, detail);
  explorer.setGraph(graph);
  window.__graphCounts = { nodes: graph.nodes.length, edges: graph.edges.length, truncated: graph.truncated };
  if (status) {
    const legend = Object.entries(LABEL_COLORS)
      .filter(([label]) => graph.nodes.some((n) => n.label === label))
      .map(([label]) => label).join(' · ');
    status.textContent =
      `${graph.nodes.length} nodes · ${graph.edges.length} edges rendered` +
      (graph.truncated ? ` (first ${NODE_CAP} nodes)` : '') +
      ` — drag to pan, wheel to zoom, click a node. Colors: ${legend}`;
  }
  const search = document.getElementById('search');
  if (search) {
    search.oninput = () => {
      explorer.searchTerm = search.value;
      explorer.draw();
    };
  }
  return explorer;
}
