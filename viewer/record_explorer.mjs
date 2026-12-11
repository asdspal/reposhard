/* Record the explorer in action: real page, real shard, real interactions.
 * Frames captured through CDP screencast while mouse events drive pan/zoom/click. */
import { createServer } from 'node:http';
import { readFile, writeFile, mkdir } from 'node:fs/promises';
import { spawn } from 'node:child_process';
import path from 'node:path';
import CDP from 'chrome-remote-interface';

const root = '/home/pauli/wspace/devpost/neo4j/reposhard';
const webDir = path.join(root, 'viewer', 'web');
const shardFile = path.join(root, 'shards', 'web', 'skeleton.rl');
const framesDir = '/tmp/explorer_frames';
const CDP_PORT = 9900 + Math.floor(Math.random() * 80);
const MIME = { '.html': 'text/html', '.js': 'text/javascript', '.wasm': 'application/wasm' };
const W = 1340, H = 860;

const server = createServer(async (req, res) => {
  const rel = req.url === '/' ? 'index.html' : req.url.replace(/^\//, '');
  try {
    const body = await readFile(path.join(webDir, rel));
    res.writeHead(200, { 'content-type': MIME[path.extname(rel)] || 'application/octet-stream' });
    res.end(body);
  } catch { res.writeHead(404); res.end(); }
});
await new Promise((r) => server.listen(0, '127.0.0.1', r));
const HTTP_PORT = server.address().port;

const chrome = spawn('google-chrome', [
  '--headless=new', '--disable-gpu', '--no-first-run', `--remote-debugging-port=${CDP_PORT}`,
  '--user-data-dir=/tmp/rec-profile', `--window-size=${W},${H}`, 'about:blank',
], { stdio: 'ignore' });
process.on('exit', () => { try { chrome.kill('SIGKILL'); } catch {} server.close(); });

let client;
for (let i = 0; i < 50; i++) {
  try { client = await CDP({ port: CDP_PORT }); break; }
  catch { await new Promise((r) => setTimeout(r, 200)); }
}
const { Page, Runtime, DOM, Emulation, Input } = client;
await Promise.all([Page.enable(), Runtime.enable(), DOM.enable()]);
await Emulation.setDeviceMetricsOverride({ width: W, height: H, deviceScaleFactor: 1, mobile: false });

await mkdir(framesDir, { recursive: true });
let frameIdx = 0;
let capturing = false;
async function captureLoop() {
  capturing = true;
  while (capturing) {
    try {
      const shot = await Page.captureScreenshot({ format: 'png' });
      const file = path.join(framesDir, `f${String(frameIdx++).padStart(5, '0')}.png`);
      await writeFile(file, Buffer.from(shot.data, 'base64'));
    } catch {}
    await new Promise((r) => setTimeout(r, 110));
  }
}

await Page.navigate({ url: `http://127.0.0.1:${HTTP_PORT}/index.html` });
await new Promise((r) => { const t = setTimeout(r, 8000); Page.loadEventFired(() => { clearTimeout(t); r(); }); });

async function evaluate(expr) {
  const reply = await Runtime.evaluate({ expression: expr, returnByValue: true, awaitPromise: true });
  if (reply.exceptionDetails) throw new Error(reply.exceptionDetails.exception?.description || reply.exceptionDetails.text);
  return reply.result.value;
}
for (let i = 0; i < 50; i++) {
  if (await evaluate('!document.getElementById("open").disabled')) break;
  await new Promise((r) => setTimeout(r, 200));
}
const doc = await DOM.getDocument();
const input = await DOM.querySelector({ nodeId: doc.root.nodeId, selector: '#file' });
await DOM.setFileInputFiles({ nodeId: input.nodeId, files: [shardFile] });

const wall0 = Date.now();
const capturePromise = captureLoop();

await evaluate('document.getElementById("open").click(); true');
for (let i = 0; i < 100; i++) {
  if ((await evaluate('JSON.stringify(window.__graphCounts || null)')) !== 'null') break;
  await new Promise((r) => setTimeout(r, 300));
}

// let the first render sit, then a slow drag-pan across the canvas
await new Promise((r) => setTimeout(r, 1800));
const cx = 470, cy = 320;
await Input.dispatchMouseEvent({ type: 'mousePressed', x: cx, y: cy, button: 'left', clickCount: 1 });
for (let step = 1; step <= 20; step++) {
  await Input.dispatchMouseEvent({ type: 'mouseMoved', x: cx + step * 6, y: cy + step * 3, button: 'left' });
  await new Promise((r) => setTimeout(r, 60));
}
await Input.dispatchMouseEvent({ type: 'mouseReleased', x: cx + 120, y: cy + 60, button: 'left', clickCount: 1 });
await new Promise((r) => setTimeout(r, 700));

// zoom in over the central cluster
for (let step = 0; step < 14; step++) {
  await Input.dispatchMouseEvent({ type: 'mouseWheel', x: cx + 100, y: cy + 40, deltaX: 0, deltaY: -60 });
  await new Promise((r) => setTimeout(r, 90));
}
await new Promise((r) => setTimeout(r, 900));

// click a node — pick a deterministic visible one through the explorer itself
const click = await evaluate(`(() => {
  const canvas = document.getElementById('graph');
  const exp = window.__explorer;
  if (!exp || !exp.graph) return null;
  const rect = canvas.getBoundingClientRect();
  const ordered = [...exp.graph.nodes].sort((a, b) => b.degree - a.degree);
  for (const top of ordered) {
    // camera transform gives canvas-relative css px; add the element offset
    const sx = top.x * exp.scale + exp.tx + rect.left;
    const sy = top.y * exp.scale + exp.ty + rect.top;
    if (sx > rect.left + 40 && sx < rect.right - 40 && sy > rect.top + 40 && sy < rect.bottom - 40) {
      return { x: Math.round(sx), y: Math.round(sy), name: top.name };
    }
  }
  return null;
})()`);
if (click) {
  console.log('clicking node', click.name, 'at', click.x, click.y);
  await Input.dispatchMouseEvent({ type: 'mousePressed', x: click.x, y: click.y, button: 'left', clickCount: 1 });
  await Input.dispatchMouseEvent({ type: 'mouseReleased', x: click.x, y: click.y, button: 'left', clickCount: 1 });
  await new Promise((r) => setTimeout(r, 2200));
}

// search highlight
await evaluate(`(() => {
  const s = document.getElementById('search');
  s.value = 'sessions';
  s.dispatchEvent(new Event('input'));
  return true;
})()`);
await new Promise((r) => setTimeout(r, 2000));

capturing = false;
await capturePromise.catch(() => {});
console.log('frames captured:', frameIdx, 'wall', (Date.now() - wall0) / 1000, 's');
chrome.kill('SIGKILL');
server.close();
process.exit(0);
