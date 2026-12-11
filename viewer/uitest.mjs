import { createServer } from 'node:http';
import { readFile } from 'node:fs/promises';
import { spawn } from 'node:child_process';
import path from 'node:path';
import CDP from 'chrome-remote-interface';

const webDir = '/home/pauli/wspace/devpost/neo4j/reposhard/viewer/web';
const CDP_PORT = 9600 + Math.floor(Math.random() * 200);
const MIME = { '.html': 'text/html', '.js': 'text/javascript', '.wasm': 'application/wasm', '.woff2': 'font/woff2' };
const server = createServer(async (req, res) => {
  const rel = req.url === '/' ? 'index.html' : req.url.replace(/^\//, '');
  try {
    const body = await readFile(path.join(webDir, rel));
    res.writeHead(200, { 'content-type': MIME[path.extname(rel)] || 'application/octet-stream' });
    res.end(body);
  } catch { res.writeHead(404); res.end(); }
});
await new Promise((r) => server.listen(0, '127.0.0.1', r));
const port = server.address().port;
const chrome = spawn('google-chrome', ['--headless=new', '--disable-gpu', '--no-first-run',
  `--remote-debugging-port=${CDP_PORT}`, '--user-data-dir=/tmp/uitest-profile', '--window-size=1340,860', 'about:blank'], { stdio: 'ignore' });
process.on('exit', () => { try { chrome.kill('SIGKILL'); } catch {} server.close(); });
let client;
for (let i = 0; i < 50; i++) {
  try { client = await CDP({ port: CDP_PORT }); break; }
  catch { await new Promise((r) => setTimeout(r, 200)); }
}
const { Page, Runtime } = client;
await Promise.all([Page.enable(), Runtime.enable()]);
const errors = [];
Runtime.exceptionThrown((ev) => errors.push((ev.exceptionDetails.exception?.description || ev.exceptionDetails.text).slice(0, 200)));
await Page.navigate({ url: `http://127.0.0.1:${port}/index.html` });
await new Promise((r) => setTimeout(r, 2500));
async function ev(expr) {
  const reply = await Runtime.evaluate({ expression: expr, returnByValue: true, awaitPromise: true });
  if (reply.exceptionDetails) throw new Error(reply.exceptionDetails.exception?.description || reply.exceptionDetails.text);
  return reply.result.value;
}
// click the skeleton sample button
await ev(`document.querySelector('[data-sample="skeleton"]').click(); true`);
for (let i = 0; i < 60; i++) {
  if (await ev('!!window.__graphCounts')) break;
  await new Promise((r) => setTimeout(r, 300));
}
console.log('sample open graphCounts:', JSON.stringify(await ev('window.__graphCounts')));
console.log('in-app class:', await ev(`document.body.classList.contains('in-app')`));
console.log('shard badge:', await ev(`document.getElementById('shard-badge').textContent`));
console.log('stats:', await ev(`document.getElementById('stats').textContent`));
console.log('chips:', await ev(`document.getElementById('chips').children.length`));
// select a node programmatically → detail panel
await ev(`window.__explorer.select(window.__explorer.nodes.find(n=>n.label==='Module').id); true`);
await new Promise((r) => setTimeout(r, 500));
console.log('detail panel on:', await ev(`document.getElementById('detail-panel').classList.contains('on')`));
console.log('detail name:', await ev(`document.getElementById('detail-name').textContent`));
console.log('neighbor groups:', await ev(`document.getElementById('detail-neighbors').children.length`));
// search flow
await ev(`const i=document.getElementById('search'); i.value='session'; i.dispatchEvent(new Event('input')); true`);
await new Promise((r) => setTimeout(r, 300));
console.log('search hits rendered:', await ev(`document.getElementById('search-results').children.length`));
console.log('highlight count:', await ev(`window.__explorer.highlightIds.size`));
console.log('page exceptions:', errors.length ? errors : 'none');
chrome.kill('SIGKILL'); server.close(); process.exit(0);
