/* RepoShard viewer: open a shard bundle in the browser, zero network after load. */
import init, { RelateDb } from './relate.js';
import { mountExplorer, LABEL_COLORS, EDGE_COLORS } from './explorer.js';

const fileInput = document.getElementById('file');
const openBtn = document.getElementById('open');
const resultArea = document.getElementById('result');
const errorArea = document.getElementById('error');

const QUERIES = [
  ['nodes', 'MATCH (n) RETURN count(n) AS c'],
  ['edges', 'MATCH ()-[r]->() RETURN count(r) AS c'],
  ['sample', 'MATCH (n) RETURN labels(n) AS labels, properties(n) AS properties LIMIT 5'],
];

let ready = false;
init().then(() => { ready = true; });

/* ----------------------------- error surface ----------------------------- */
let errorTimer = null;
function showError(text) {
  errorArea.textContent = text;
  errorArea.classList.add('on');
  if (errorTimer) clearTimeout(errorTimer);
  if (text) {
    errorTimer = setTimeout(() => {
      errorArea.classList.remove('on');
      errorTimer = null;
      setTimeout(() => { if (!errorArea.classList.contains('on')) errorArea.textContent = ''; }, 400);
    }, 7000);
  }
}

/* ------------------------------ the sky ---------------------------------- */
function startSky() {
  const canvas = document.getElementById('sky');
  const ctx = canvas.getContext('2d');
  let stars = [];
  let w = 0; let h = 0;

  function resize() {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    w = window.innerWidth; h = window.innerHeight;
    canvas.width = w * dpr; canvas.height = h * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const count = Math.round((w * h) / 11000);
    stars = Array.from({ length: count }, (_, i) => ({
      x: Math.random() * w,
      y: Math.random() * h,
      r: 0.4 + Math.random() * 1.3,
      vx: (Math.random() - 0.5) * 0.06,
      vy: (Math.random() - 0.5) * 0.06,
      tw: Math.random() * Math.PI * 2,   // twinkle phase
      tws: 0.3 + Math.random() * 0.9,    // twinkle speed
    }));
  }
  resize();
  window.addEventListener('resize', resize);

  let running = true;
  function frame(t) {
    if (!running) return;
    if (!document.body.classList.contains('in-app')) {
      ctx.clearRect(0, 0, w, h);
      const time = t / 1000;
      // constellation threads
      ctx.lineWidth = 0.5;
      for (let i = 0; i < stars.length; i++) {
        const a = stars[i];
        for (let j = i + 1; j < Math.min(i + 7, stars.length); j++) {
          const b = stars[j];
          const dx = a.x - b.x; const dy = a.y - b.y;
          const d2 = dx * dx + dy * dy;
          if (d2 < 110 * 110) {
            const alpha = (1 - Math.sqrt(d2) / 110) * 0.14;
            ctx.strokeStyle = `rgba(110,168,255,${alpha})`;
            ctx.beginPath();
            ctx.moveTo(a.x, a.y);
            ctx.lineTo(b.x, b.y);
            ctx.stroke();
          }
        }
      }
      for (const s of stars) {
        s.x += s.vx; s.y += s.vy;
        if (s.x < -5) s.x = w + 5; if (s.x > w + 5) s.x = -5;
        if (s.y < -5) s.y = h + 5; if (s.y > h + 5) s.y = -5;
        const twinkle = 0.45 + 0.55 * (0.5 + 0.5 * Math.sin(time * s.tws + s.tw));
        ctx.globalAlpha = twinkle;
        ctx.fillStyle = '#c8d8f8';
        ctx.beginPath();
        ctx.arc(s.x, s.y, s.r, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.globalAlpha = 1;
    }
    requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);
}
startSky();

/* --------------------------- explorer wiring ----------------------------- */
let explorer = null;

function describeShard(fileName) {
  document.getElementById('shard-badge').textContent = fileName;
}

function populateChrome() {
  if (!explorer) return;
  const counts = window.__graphCounts;
  document.getElementById('stats').textContent =
    `${counts.nodes} nodes · ${counts.edges} edges${counts.truncated ? ' · truncated to cap' : ''}`;

  // node-type chips with counts
  const chipsEl = document.getElementById('chips');
  chipsEl.innerHTML = '';
  const byLabel = new Map();
  for (const n of explorer.nodes) byLabel.set(n.label, (byLabel.get(n.label) || 0) + 1);
  const hidden = new Set();
  for (const [label, count] of [...byLabel.entries()].sort((a, b) => b[1] - a[1])) {
    const chip = document.createElement('button');
    chip.className = 'chip';
    const color = LABEL_COLORS[label] || '#8a919e';
    chip.innerHTML = `<span class="dot" style="background:${color}"></span>${label}<span class="n">${count}</span>`;
    chip.addEventListener('click', () => {
      if (hidden.has(label)) { hidden.delete(label); chip.classList.remove('off'); }
      else { hidden.add(label); chip.classList.add('off'); }
      explorer.setHiddenLabels(hidden);
    });
    chipsEl.appendChild(chip);
  }

  // edge legend
  const legendEl = document.getElementById('legend');
  legendEl.innerHTML = '';
  const types = new Set(explorer.edges.map((e) => e.type));
  for (const type of types) {
    const row = document.createElement('div');
    row.className = 'legend-row';
    const color = (EDGE_COLORS[type] || 'rgba(148,178,255,0.3)').replace(/[\d.]+\)$/, '0.9)');
    row.innerHTML = `<span class="legend-swatch" style="background:${color}"></span>${type.toLowerCase().replace(/_/g, ' ')}`;
    legendEl.appendChild(row);
  }
}

function showDetail(node) {
  const panel = document.getElementById('detail-panel');
  if (!node) { panel.classList.remove('on'); return; }
  panel.classList.add('on');
  const color = LABEL_COLORS[node.label] || '#8a919e';
  document.querySelector('#detail-type .dot').style.background = color;
  document.getElementById('detail-type-name').textContent = node.label;
  document.getElementById('detail-name').textContent = node.name;

  const propsEl = document.getElementById('detail-props');
  propsEl.innerHTML = '';
  const keys = Object.keys(node.props).filter((k) => k !== 'name').sort();
  for (const k of keys.slice(0, 14)) {
    const tr = document.createElement('tr');
    const v = String(node.props[k]);
    tr.innerHTML = `<td>${k}</td><td></td>`;
    tr.children[1].textContent = v.length > 120 ? v.slice(0, 120) + '…' : v;
    propsEl.appendChild(tr);
  }

  const nbEl = document.getElementById('detail-neighbors');
  nbEl.innerHTML = '';
  const neighbors = explorer.neighborsOf(node);
  if (neighbors.length) {
    const groups = new Map();
    for (const nb of neighbors) {
      const key = `${nb.dir === 'out' ? '→' : '←'} ${nb.type}`;
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(nb.node);
    }
    for (const [key, nodes] of groups) {
      const group = document.createElement('div');
      group.className = 'neighbor-group';
      const head = document.createElement('p');
      head.className = 'neighbor-type';
      head.textContent = `${key} · ${nodes.length}`;
      group.appendChild(head);
      for (const target of nodes.slice(0, 12)) {
        const btn = document.createElement('button');
        btn.className = 'neighbor';
        btn.textContent = target.name;
        btn.addEventListener('click', () => {
          explorer.select(target.id);
          explorer.zoomTo(target, Math.max(explorer.scale, 1.2));
        });
        group.appendChild(btn);
      }
      nbEl.appendChild(group);
    }
  }
}

/* ------------------------------- search ---------------------------------- */
function wireSearch() {
  const input = document.getElementById('search');
  const results = document.getElementById('search-results');

  function run() {
    if (!explorer) return;
    const q = input.value.trim().toLowerCase();
    results.innerHTML = '';
    if (!q) {
      results.classList.remove('on');
      explorer.highlight([]);
      return;
    }
    const hits = explorer.nodes
      .filter((n) => n.name.toLowerCase().includes(q) || String(n.props.path || '').toLowerCase().includes(q))
      .sort((a, b) => b.degree - a.degree);
    explorer.highlight(hits.map((n) => n.id));
    const total = hits.length;
    for (const n of hits.slice(0, 30)) {
      const btn = document.createElement('button');
      btn.className = 'hit';
      const color = LABEL_COLORS[n.label] || '#8a919e';
      btn.innerHTML = `<span class="dot" style="background:${color}"></span>`;
      btn.appendChild(document.createTextNode(n.name));
      btn.addEventListener('click', () => {
        explorer.select(n.id);
        explorer.zoomTo(n, Math.max(explorer.scale, 1.4));
      });
      results.appendChild(btn);
    }
    if (total > 30) {
      const note = document.createElement('button');
      note.className = 'hit';
      note.disabled = true;
      note.innerHTML = `<span class="count-note">… and ${total - 30} more highlighted on the canvas</span>`;
      results.appendChild(note);
    }
    results.classList.add('on');
  }

  input.addEventListener('input', run);
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      const first = results.querySelector('.hit:not([disabled])');
      if (first) first.click();
    } else if (e.key === 'Escape') {
      input.value = '';
      run();
      input.blur();
    }
  });
  window.addEventListener('keydown', (e) => {
    if (e.key === '/' && document.activeElement !== input && document.body.classList.contains('in-app')) {
      e.preventDefault();
      input.focus();
    }
  });
}
wireSearch();

/* ------------------------------ open flow -------------------------------- */
fileInput.addEventListener('change', () => {
  const f = fileInput.files && fileInput.files[0];
  document.getElementById('file-name').textContent = f ? f.name : '';
  document.getElementById('file-label').textContent = f ? 'shard ready —' : 'Choose a shard file';
});

async function openBytes(bytes, fileName) {
  openBtn.disabled = true;  // disabled while a read runs
  showError('');
  resultArea.textContent = '';
  document.getElementById('loading').classList.add('on');
  try {
    if (!ready) {
      await init();
      ready = true;
    }
    const db = RelateDb.openBundle(bytes);
    window.__relateDb = db;
    window.__openCount = (window.__openCount || 0) + 1;
    const out = [];
    for (const [label, query] of QUERIES) {
      const reply = db.execute(query);
      out.push(`== ${label}: ${query}\n${reply}`);
    }
    resultArea.textContent = out.join('\n\n');
    try {
      explorer = mountExplorer(db);
      window.__explorer = explorer;
      explorer.onSelect = showDetail;
      explorer.onHover = (node, x, y) => {
        const tip = document.getElementById('tooltip');
        if (!node) { tip.style.display = 'none'; return; }
        tip.textContent = `${node.name} · ${node.label}`;
        tip.style.display = 'block';
        tip.style.left = `${Math.min(x + 14, window.innerWidth - 330)}px`;
        tip.style.top = `${y + 52 + 10}px`;
      };
      // reset per-shard UI state: a previous shard's selection, search and
      // detail panel must not leak into the new shard's view
      const searchInput = document.getElementById('search');
      searchInput.value = '';
      document.getElementById('search-results').innerHTML = '';
      document.getElementById('search-results').classList.remove('on');
      document.getElementById('detail-panel').classList.remove('on');
      describeShard(fileName);
      populateChrome();
      document.body.classList.add('in-app');
      explorer._resize();
      explorer.fit(false);
    } catch (graphExc) {
      showError('graph render: ' + String(graphExc && graphExc.message ? graphExc.message : graphExc));
    }
  } catch (exc) {
    showError(String(exc && exc.message ? exc.message : exc));
  } finally {
    document.getElementById('loading').classList.remove('on');
    openBtn.disabled = false;
  }
}

openBtn.addEventListener('click', async () => {
  // disable synchronously: a rapid second click must be a no-op (T-024)
  openBtn.disabled = true;
  const file = fileInput.files && fileInput.files[0];
  if (!file) {
    showError('choose a .rl shard file first');
    openBtn.disabled = false;
    return;
  }
  const bytes = new Uint8Array(await file.arrayBuffer());
  await openBytes(bytes, file.name);
});

/* sample shards: fetched once from this same static host, then opened
 * through exactly the same local pipeline as a user file. */
for (const btn of document.querySelectorAll('.sample-btn')) {
  btn.addEventListener('click', async () => {
    const name = btn.dataset.sample;
    document.getElementById('loading').classList.add('on');
    document.body.classList.add('in-app');
    try {
      const reply = await fetch(`shards/${name}.rl`);
      if (!reply.ok) throw new Error(`sample shard ${name}.rl: HTTP ${reply.status}`);
      const bytes = new Uint8Array(await reply.arrayBuffer());
      await openBytes(bytes, `${name}.rl (sample)`);
    } catch (exc) {
      showError(String(exc && exc.message ? exc.message : exc));
      document.getElementById('loading').classList.remove('on');
    }
  });
}

/* app bar controls */
document.getElementById('fit-btn').addEventListener('click', () => { if (explorer) explorer.fit(true); });
document.getElementById('new-btn').addEventListener('click', () => {
  document.body.classList.remove('in-app');
});
document.getElementById('about-btn').addEventListener('click', () => {
  document.body.classList.remove('in-app');
});
document.getElementById('detail-close').addEventListener('click', () => {
  if (explorer) explorer.select(null);
});
