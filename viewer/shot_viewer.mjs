import { createServer } from 'node:http';
import { readFile, writeFile } from 'node:fs/promises';
import { spawn } from 'node:child_process';
import path from 'node:path';
import url from 'node:url';
import CDP from 'chrome-remote-interface';

const root = '/home/pauli/wspace/devpost/neo4j/reposhard';
const webDir = path.join(root, 'viewer', 'web');
const shardFile = process.argv[2].includes('/') ? process.argv[2] : path.join(root, 'shards', 'web', process.argv[2]);
const outPng = process.argv[3] || '/tmp/viewer_shot.png';
const CDP_PORT = 9800 + Math.floor(Math.random() * 150);
const MIME = { '.html': 'text/html', '.js': 'text/javascript', '.wasm': 'application/wasm' };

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
  '--user-data-dir=/tmp/shot-profile', '--window-size=1340,860', 'about:blank',
], { stdio: 'ignore' });
process.on('exit', () => { try { chrome.kill('SIGKILL'); } catch {} server.close(); });

let client;
for (let i = 0; i < 50; i++) {
  try { client = await CDP({ port: CDP_PORT }); break; }
  catch { await new Promise((r) => setTimeout(r, 200)); }
}
const { Page, Runtime, DOM, Emulation } = client;
await Promise.all([Page.enable(), Runtime.enable(), DOM.enable()]);
Runtime.exceptionThrown((ev) => {
  console.log('PAGE_EXCEPTION:', (ev.exceptionDetails.exception?.description || ev.exceptionDetails.text).slice(0, 400));
});
Runtime.consoleAPICalled((ev) => {
  if (ev.type === 'error') console.log('CONSOLE_ERROR:', JSON.stringify(ev.args).slice(0, 300));
});
await Emulation.setDeviceMetricsOverride({ width: 1340, height: 860, deviceScaleFactor: 1, mobile: false });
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
await evaluate('document.getElementById("open").click(); true');
for (let i = 0; i < 100; i++) {
  const counts = await evaluate('JSON.stringify(window.__graphCounts || null)');
  if (counts !== 'null') break;
  await new Promise((r) => setTimeout(r, 300));
  if (i === 99) {
    console.log('errarea:', await evaluate('document.getElementById("error").textContent.slice(0,400)'));
    console.log('result tail:', await evaluate('document.getElementById("result").textContent.slice(-200)'));
    throw new Error('graph never rendered');
  }
}
console.log('counts:', await evaluate('JSON.stringify(window.__graphCounts)'));
console.log('errarea:', await evaluate('document.getElementById("error").textContent.slice(0,300)'));
await new Promise((r) => setTimeout(r, 800));
const shot = await Page.captureScreenshot({ format: 'png' });
await writeFile(outPng, Buffer.from(shot.data, 'base64'));
console.log('screenshot:', outPng);
chrome.kill('SIGKILL');
server.close();
process.exit(0);
