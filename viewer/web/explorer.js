/* RepoShard graph explorer: renders a shard's nodes and edges on canvas.
 * Same zero-network contract as the viewer: everything runs in this page. */
import { parseEnvelope } from './envelope.js';

const NODE_CAP = 1200;
const EDGE_CAP = 4000;

export const LABEL_COLORS = {
  File: '#64b5f6', Module: '#4dd0b8', PublicAPI: '#8fd460',
  Symbol: '#f0a35e', Test: '#b89ae0', Commit: '#e07a7a',
};
const FALLBACK_COLOR = '#8a919e';

export const EDGE_COLORS = {
  CALLS: 'rgba(240,163,94,0.5)', IMPORTS: 'rgba(100,181,246,0.42)',
  TESTED_BY: 'rgba(184,154,224,0.5)', DEFINED_IN: 'rgba(148,178,255,0.16)',
  EXPOSES: 'rgba(143,212,96,0.4)', CO_CHANGED_WITH: 'rgba(224,122,122,0.5)',
  COOCCURS: 'rgba(224,122,122,0.4)',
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

/* deterministic pseudo-random from an index — stable layouts across runs */
function jitter(i, salt) {
  const x = Math.sin(i * 127.1 + salt * 311.7) * 43758.5453;
  return x - Math.floor(x) - 0.5;
}

/* --- force-directed layout: spring edges + pairwise repulsion + gravity - */
export function layout(graph, width, height, iterations) {
  const nodes = graph.nodes;
  const byId = new Map(nodes.map((n, i) => [n.id, i]));
  const cx = width / 2;
  const cy = height / 2;
  nodes.forEach((n, i) => {
    const angle = (i / nodes.length) * Math.PI * 2;
    n.x = cx + Math.cos(angle) * Math.min(width, height) * 0.35 + jitter(i, 1) * 16;
    n.y = cy + Math.sin(angle) * Math.min(width, height) * 0.35 + jitter(i, 2) * 16;
    n.vx = 0; n.vy = 0;
  });

  // degree + index edges once
  const nodeEdges = new Map(nodes.map((n) => [n.id, []]));
  const indexed = [];
  for (const e of graph.edges) {
    const a = byId.get(e.src);
    const b = byId.get(e.dst);
    if (a === undefined || b === undefined) continue;
    indexed.push([a, b, e.type]);
    nodeEdges.get(nodes[a].id).push(nodes[b].id);
    nodeEdges.get(nodes[b].id).push(nodes[a].id);
    nodes[a].degree += 1;
    nodes[b].degree += 1;
  }
  graph.nodeEdges = nodeEdges;

  const k = Math.sqrt((width * height) / Math.max(nodes.length, 1)) * 1.05;
  let temperature = Math.min(width, height) * 0.12;
  const cooling = temperature / iterations;

  for (let iter = 0; iter < iterations; iter++) {
    for (let i = 0; i < nodes.length; i++) {
      const a = nodes[i];
      let fx = 0; let fy = 0;
      for (let j = 0; j < nodes.length; j++) {
        if (i === j) continue;
        const b = nodes[j];
        let dx = a.x - b.x; let dy = a.y - b.y;
        let d2 = dx * dx + dy * dy;
        if (d2 < 0.01) { dx = jitter(i * nodes.length + j, 3); dy = jitter(i * nodes.length + j, 4); d2 = 1; }
        const d = Math.sqrt(d2);
        if (d > k * 6) continue;  // locality cutoff: far nodes barely matter
        const force = (k * k) / d2;
        fx += (dx / d) * force;
        fy += (dy / d) * force;
      }
      // gravity toward center keeps islands in frame
      fx += (cx - a.x) * 0.012;
      fy += (cy - a.y) * 0.012;
      a.vx = fx; a.vy = fy;
    }
    // springs
    for (const [a, b] of indexed) {
      const na = nodes[a]; const nb = nodes[b];
      const dx = nb.x - na.x; const dy = nb.y - na.y;
      const d = Math.max(Math.sqrt(dx * dx + dy * dy), 0.01);
      const force = (d - k) / k * 0.6;
      const fx = (dx / d) * force;
      const fy = (dy / d) * force;
      na.vx += fx; na.vy += fy;
      nb.vx -= fx; nb.vy -= fy;
    }
    for (const n of nodes) {
      const speed = Math.max(Math.sqrt(n.vx * n.vx + n.vy * n.vy), 0.001);
      const capped = Math.min(speed, temperature);
      n.x += (n.vx / speed) * capped;
      n.y += (n.vy / speed) * capped;
    }
    temperature -= cooling;
  }
  return graph;
}

/* ------------------------------- Explorer ------------------------------- */
export class Explorer {
  constructor(canvas, graph) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    this.graph = graph;
    this.nodes = graph.nodes;
    this.edges = graph.edges;
    this.byId = new Map(this.nodes.map((n) => [n.id, n]));

    // camera
    this.scale = 1; this.tx = 0; this.ty = 0;

    // interaction state
    this.hover = null;
    this.selected = null;
    this.highlightIds = new Set();
    this.hiddenLabels = new Set();
    this.onSelect = null;   // callback(node|null)
    this.onHover = null;    // callback(node|null, x, y)

    this._resize();
    this._bindInput();
    this.fit(false);
    this._frame = this._frame.bind(this);
    this._dirty = true;
    requestAnimationFrame(this._frame);
  }

  _resize() {
    const dpr = window.devicePixelRatio || 1;
    const rect = this.canvas.getBoundingClientRect();
    this.width = rect.width; this.height = rect.height;
    this.canvas.width = Math.round(rect.width * dpr);
    this.canvas.height = Math.round(rect.height * dpr);
    this.dpr = dpr;
    this._dirty = true;
  }

  /* world <-> screen */
  _toScreen(x, y) {
    return [(x * this.scale + this.tx) * this.dpr, (y * this.scale + this.ty) * this.dpr];
  }
  _toWorld(sx, sy) {
    return [(sx - this.tx) / this.scale, (sy - this.ty) / this.scale];
  }

  fit(animate = true) {
    if (!this.nodes.length) return;
    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    for (const n of this.nodes) {
      if (n.x < minX) minX = n.x;
      if (n.y < minY) minY = n.y;
      if (n.x > maxX) maxX = n.x;
      if (n.y > maxY) maxY = n.y;
    }
    const w = Math.max(maxX - minX, 1); const h = Math.max(maxY - minY, 1);
    const pad = 70;
    const scale = Math.min((this.width - pad * 2) / w, (this.height - pad * 2) / h, 2.5);
    const cx = (minX + maxX) / 2; const cy = (minY + maxY) / 2;
    const tx = this.width / 2 - cx * scale;
    const ty = this.height / 2 - cy * scale;
    if (animate) {
      this._animateCamera(scale, tx, ty);
    } else {
      this.scale = scale; this.tx = tx; this.ty = ty;
      this._dirty = true;
    }
  }

  zoomTo(node, scale = 1.6) {
    const tx = this.width / 2 - node.x * scale;
    const ty = this.height / 2 - node.y * scale;
    this._animateCamera(scale, tx, ty);
  }

  _animateCamera(scale, tx, ty) {
    this._anim = {
      fromScale: this.scale, fromTx: this.tx, fromTy: this.ty,
      toScale: scale, toTx: tx, toTy: ty,
      start: performance.now(), duration: 550,
    };
    this._dirty = true;
  }

  _stepCamera(now) {
    if (!this._anim) return;
    const a = this._anim;
    let t = (now - a.start) / a.duration;
    if (t >= 1) { t = 1; }
    // exponential ease-out
    const e = t === 1 ? 1 : 1 - Math.pow(2, -10 * t);
    this.scale = a.fromScale + (a.toScale - a.fromScale) * e;
    this.tx = a.fromTx + (a.toTx - a.fromTx) * e;
    this.ty = a.fromTy + (a.toTy - a.fromTy) * e;
    this._dirty = true;
    if (t === 1) this._anim = null;
  }

  _bindInput() {
    const c = this.canvas;
    let drag = null;

    c.addEventListener('mousedown', (e) => {
      drag = { x: e.offsetX, y: e.offsetY, tx: this.tx, ty: this.ty };
      c.classList.add('dragging');
    });
    window.addEventListener('mousemove', (e) => {
      if (drag) {
        const rect = c.getBoundingClientRect();
        const ox = e.clientX - rect.left; const oy = e.clientY - rect.top;
        const ddx = ox - drag.x; const ddy = oy - drag.y;
        this.tx = drag.tx + ddx; this.ty = drag.ty + ddy;
        this._anim = null;
        this._dirty = true;
      }
    });
    window.addEventListener('mouseup', () => {
      drag = null;
      c.classList.remove('dragging');
    });
    c.addEventListener('click', (e) => {
      const [wx, wy] = this._toWorld(e.offsetX, e.offsetY);
      const n = this._pick(wx, wy, 14 / this.scale + 4);
      this.select(n ? n.id : null);
    });
    c.addEventListener('mousemove', (e) => {
      if (drag) return;
      const [wx, wy] = this._toWorld(e.offsetX, e.offsetY);
      const n = this._pick(wx, wy, 12 / this.scale + 3);
      if (n !== this.hover) {
        this.hover = n;
        c.classList.toggle('hovering', !!n);
        this._dirty = true;
      }
      if (this.onHover) this.onHover(n, e.offsetX, e.offsetY);
    });
    c.addEventListener('mouseleave', () => {
      this.hover = null;
      if (this.onHover) this.onHover(null, 0, 0);
      this._dirty = true;
    });
    c.addEventListener('wheel', (e) => {
      e.preventDefault();
      const factor = Math.exp(-e.deltaY * 0.0012);
      const newScale = Math.min(Math.max(this.scale * factor, 0.08), 8);
      // zoom centered on cursor
      const cxp = e.offsetX; const cyp = e.offsetY;
      this.tx = cxp - (cxp - this.tx) * (newScale / this.scale);
      this.ty = cyp - (cyp - this.ty) * (newScale / this.scale);
      this.scale = newScale;
      this._anim = null;
      this._dirty = true;
    }, { passive: false });

    window.addEventListener('resize', () => this._resize());
  }

  _pick(wx, wy, radius) {
    let best = null; let bestD2 = radius * radius;
    for (const n of this.nodes) {
      if (this.hiddenLabels.has(n.label)) continue;
      const dx = n.x - wx; const dy = n.y - wy;
      const d2 = dx * dx + dy * dy;
      if (d2 < bestD2) { bestD2 = d2; best = n; }
    }
    return best;
  }

  select(id) {
    this.selected = id === null ? null : this.byId.get(id) || null;
    if (this.onSelect) this.onSelect(this.selected);
    this._dirty = true;
  }

  highlight(ids) {
    this.highlightIds = ids instanceof Set ? ids : new Set(ids);
    this._dirty = true;
  }

  setHiddenLabels(labels) {
    this.hiddenLabels = new Set(labels);
    this._dirty = true;
  }

  visibleNodes() {
    return this.nodes.filter((n) => !this.hiddenLabels.has(n.label));
  }

  neighborsOf(node) {
    const out = [];
    for (const e of this.edges) {
      if (e.src === node.id) out.push({ type: e.type, dir: 'out', node: this.byId.get(e.dst) });
      else if (e.dst === node.id) out.push({ type: e.type, dir: 'in', node: this.byId.get(e.src) });
    }
    return out.filter((x) => x.node);
  }

  _frame(now) {
    this._stepCamera(now);
    if (this._dirty) {
      this._render();
      this._dirty = false;
    }
    requestAnimationFrame(this._frame);
  }

  _render() {
    const ctx = this.ctx;
    const dpr = this.dpr;
    ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);
    ctx.save();
    ctx.scale(dpr, dpr);

    const visible = new Set();
    for (const n of this.nodes) if (!this.hiddenLabels.has(n.label)) visible.add(n.id);

    // neighborhood emphasis when hovering/selecting
    const focus = this.selected || this.hover;
    let focusNeighbors = null;
    if (focus) {
      focusNeighbors = new Set([focus.id]);
      for (const e of this.edges) {
        if (e.src === focus.id) focusNeighbors.add(e.dst);
        if (e.dst === focus.id) focusNeighbors.add(e.src);
      }
    }

    // edges
    for (const e of this.edges) {
      if (!visible.has(e.src) || !visible.has(e.dst)) continue;
      const a = this.byId.get(e.src); const b = this.byId.get(e.dst);
      const [x1, y1] = [a.x * this.scale + this.tx, a.y * this.scale + this.ty];
      const [x2, y2] = [b.x * this.scale + this.tx, b.y * this.scale + this.ty];
      // cull offscreen
      if ((x1 < -50 && x2 < -50) || (y1 < -50 && y2 < -50) ||
          (x1 > this.width + 50 && x2 > this.width + 50) ||
          (y1 > this.height + 50 && y2 > this.height + 50)) continue;
      const isFocus = focus && (e.src === focus.id || e.dst === focus.id);
      ctx.strokeStyle = isFocus
        ? (EDGE_COLORS[e.type] || 'rgba(148,178,255,0.5)')
        : (EDGE_COLORS[e.type] || 'rgba(148,178,255,0.14)');
      ctx.globalAlpha = focus && !isFocus ? 0.12 : (isFocus ? 0.9 : 1);
      ctx.lineWidth = isFocus ? 1.4 : 0.7;
      ctx.beginPath();
      ctx.moveTo(x1, y1);
      ctx.lineTo(x2, y2);
      ctx.stroke();
    }
    ctx.globalAlpha = 1;

    // node radius in screen px grows gently with degree
    const baseR = (deg) => 2.2 + Math.sqrt(deg) * 1.5;

    // pass 1: nodes (no labels)
    const labelQueue = [];
    for (const n of this.nodes) {
      if (!visible.has(n.id)) continue;
      const x = n.x * this.scale + this.tx;
      const y = n.y * this.scale + this.ty;
      if (x < -30 || y < -30 || x > this.width + 30 || y > this.height + 30) continue;
      const r = baseR(n.degree) * Math.min(Math.sqrt(this.scale), 1.6) * 0.9;
      const color = LABEL_COLORS[n.label] || FALLBACK_COLOR;
      const dimmed = focusNeighbors && !focusNeighbors.has(n.id);

      ctx.globalAlpha = dimmed ? 0.14 : 1;

      const isFocus = focus && n.id === focus.id;
      const isHl = this.highlightIds.has(n.id);
      if (isFocus || isHl) {
        ctx.shadowColor = color;
        ctx.shadowBlur = 16;
      }
      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.arc(x, y, isFocus ? r * 1.35 : r, 0, Math.PI * 2);
      ctx.fill();
      ctx.shadowBlur = 0;

      if (this.selected && n.id === this.selected.id) {
        ctx.strokeStyle = 'rgba(255,255,255,0.85)';
        ctx.lineWidth = 1.2;
        ctx.beginPath();
        ctx.arc(x, y, r * 1.35 + 3.5, 0, Math.PI * 2);
        ctx.stroke();
      } else if (isHl && !isFocus) {
        ctx.strokeStyle = color;
        ctx.lineWidth = 1;
        ctx.globalAlpha = dimmed ? 0.14 : 0.75;
        ctx.beginPath();
        ctx.arc(x, y, r + 3, 0, Math.PI * 2);
        ctx.stroke();
        ctx.globalAlpha = dimmed ? 0.14 : 1;
      }
      if (!dimmed) labelQueue.push({ n, x, y, r, isFocus, isHl });
    }

    // pass 2: labels with greedy screen-space collision — the map reads
    // like a star chart, not a carpet of text. Priority: focus, highlight,
    // then descending degree; a label is drawn only if it overlaps nothing
    // already placed.
    labelQueue.sort((a, b) => {
      const pa = (a.isFocus ? 1e9 : 0) + (a.isHl ? 1e6 : 0) + a.n.degree;
      const pb = (b.isFocus ? 1e9 : 0) + (b.isHl ? 1e6 : 0) + b.n.degree;
      return pb - pa;
    });
    const placed = [];
    const LABEL_CAP = 70;
    let drawn = 0;
    for (const item of labelQueue) {
      if (drawn >= LABEL_CAP && !item.isFocus) break;
      const { n, x, y, r, isFocus } = item;
      // zoom gate: non-priority labels appear only when the camera is close
      // enough that text relates to nodes legibly, or the node is a hub.
      if (!item.isFocus && !item.isHl) {
        const hub = n.degree >= this._labelDegreeThreshold();
        if (!hub && this.scale < 0.85) continue;
        if (hub && this.scale < 0.25) continue;
      }
      const label = n.props.name || n.props.path || String(n.id);
      const text = label.length > 30 ? '…' + label.slice(-29) : label;
      ctx.font = `${isFocus ? '600 ' : ''}10.5px "IBM Plex Mono", monospace`;
      const w = ctx.measureText(text).width;
      const rect = { x0: x - w / 2 - 3, y0: y - r - 17, x1: x + w / 2 + 3, y1: y - r - 3 };
      let blocked = false;
      for (const p of placed) {
        if (rect.x0 < p.x1 && rect.x1 > p.x0 && rect.y0 < p.y1 && rect.y1 > p.y0) { blocked = true; break; }
      }
      if (blocked && !isFocus) continue;
      placed.push(rect);
      drawn += 1;
      ctx.textAlign = 'center';
      ctx.strokeStyle = 'rgba(4,7,13,0.9)';
      ctx.lineWidth = 3;
      ctx.strokeText(text, x, y - r - 6);
      ctx.fillStyle = isFocus ? '#eef3ff' : 'rgba(190,202,230,0.85)';
      ctx.fillText(text, x, y - r - 6);
    }
    ctx.globalAlpha = 1;
    ctx.restore();
  }

  _labelDegreeThreshold() {
    if (!this._degreeCache) {
      const degs = this.nodes.map((n) => n.degree).sort((a, b) => b - a);
      this._degreeCache = degs[Math.min(11, Math.max(degs.length - 1, 0))] || 0;
    }
    return this._degreeCache;
  }
}

export function mountExplorer(db) {
  const graph = extractGraph(db);
  const canvas = document.getElementById('graph');
  // layout in a virtual space, then fit() maps it to the screen
  layout(graph, 1600, 1000, 320);
  const explorer = new Explorer(canvas, graph);
  window.__graphCounts = { nodes: graph.nodes.length, edges: graph.edges.length, truncated: graph.truncated };
  return explorer;
}
