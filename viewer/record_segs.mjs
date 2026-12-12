/* Three choreographed segments for the final demo video.
 * Uses CDP screencast WITH frame acks — the ack is what makes headless stream. */
import { createServer } from 'node:http';
import { readFile, writeFile, mkdir } from 'node:fs/promises';
import { spawn } from 'node:child_process';
import path from 'node:path';
import CDP from 'chrome-remote-interface';

const root = '/home/pauli/wspace/devpost/neo4j/reposhard';
const webDir = path.join(root, 'viewer', 'web');
const outDir = '/tmp/vidprod/footage';
const CDP_PORT = 9100 + Math.floor(Math.random() * 200);
const MIME = { '.html': 'text/html', '.js': 'text/javascript', '.wasm': 'application/wasm', '.woff2': 'font/woff2' };
const W = 1280, H = 720;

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
  '--user-data-dir=/tmp/vidprod-profile', `--window-size=${W},${H}`, '--hide-scrollbars', 'about:blank',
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

// --- screencast with acks: frame capture state
let currentSeg = null;
let segCount = {};
Page.screencastFrame(async ({ data, sessionId }) => {
  if (currentSeg) {
    const n = (segCount[currentSeg] = (segCount[currentSeg] || 0) + 1);
    const file = path.join(outDir, currentSeg, `f${String(n).padStart(5, '0')}.jpg`);
    writeFile(file, Buffer.from(data, 'base64')).catch(() => {});
  }
  try { await Page.screencastFrameAck({ sessionId }); } catch {}
});

async function evaluate(expr) {
  const reply = await Runtime.evaluate({ expression: expr, returnByValue: true, awaitPromise: true });
  if (reply.exceptionDetails) throw new Error((reply.exceptionDetails.exception?.description || reply.exceptionDetails.text).slice(0, 300));
  return reply.result.value;
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

await mkdir(path.join(outDir, 'seg1'), { recursive: true });
await mkdir(path.join(outDir, 'seg2'), { recursive: true });
await mkdir(path.join(outDir, 'seg3'), { recursive: true });

await Page.navigate({ url: `http://127.0.0.1:${HTTP_PORT}/index.html` });
await sleep(3000);
await Page.startScreencast({ format: 'jpeg', quality: 82, everyNthFrame: 1 });

// ---------- SEG 1: hero → click skeleton sample → transition (10s) ----------
currentSeg = 'seg1';
await sleep(2500);  // hero sits with the sky drifting
await evaluate(`document.querySelector('[data-sample="skeleton"]').click(); true`);
await sleep(7500);  // transition + graph settle

// ---------- SEG 2: overview → dive to hub → click → detail (22s) ----------
currentSeg = 'seg2';
await sleep(3000);  // hold the fitted constellation overview
// pick the highest-degree Module — deterministic target
const target = await evaluate(`(() => {
  const exp = window.__explorer;
  const mods = exp.graph.nodes.filter(n => n.label === 'Module').sort((a,b) => b.degree - a.degree);
  const t = mods[0] || exp.graph.nodes.sort((a,b) => b.degree-a.degree)[0];
  return { id: t.id, name: t.name };
})()`);
console.log('seg2 diving to', JSON.stringify(target));
// smooth camera dive using the explorer's own animation
await evaluate(`(() => {
  const exp = window.__explorer;
  const t = exp.byId.get(${target.id});
  exp.zoomTo(t, 2.2);
  return true;
})()`);
await sleep(2500);  // the flight itself, recorded
// select it — detail panel slides in, node glows
await evaluate(`window.__explorer.select(${target.id}); true`);
await sleep(6500);  // detail panel reads: props, neighbors, glow
// hover-drift slightly for life
await Input.dispatchMouseEvent({ type: 'mouseMoved', x: 640, y: 380 });
await sleep(500);
await Input.dispatchMouseEvent({ type: 'mouseMoved', x: 660, y: 390 });
await sleep(2500);

// ---------- SEG 3: search highlight, then deps shard (16s) ----------
currentSeg = 'seg3';
await evaluate(`(() => {
  const s = document.getElementById('search');
  s.value = 'sessions';
  s.dispatchEvent(new Event('input'));
  return true;
})()`);
await sleep(4500);
// open the deps sample for the dense web — back to hero, click deps
await evaluate(`document.body.classList.remove('in-app'); true`);
await sleep(1200);
await evaluate(`document.querySelector('[data-sample="deps"]').click(); true`);
await sleep(5500);
// slow pan drift across the deps web
await Input.dispatchMouseEvent({ type: 'mousePressed', x: 640, y: 400, button: 'left', clickCount: 1 });
for (let step = 1; step <= 16; step++) {
  await Input.dispatchMouseEvent({ type: 'mouseMoved', x: 640 - step * 4, y: 400 + step * 1.5, button: 'left' });
  await sleep(90);
}
await Input.dispatchMouseEvent({ type: 'mouseReleased', x: 576, y: 424, button: 'left', clickCount: 1 });
await sleep(2000);

currentSeg = null;
try { await Page.stopScreencast(); } catch {}
console.log('frames per segment:', JSON.stringify(segCount));
chrome.kill('SIGKILL');
server.close();
process.exit(0);
