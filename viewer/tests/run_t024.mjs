/* T-024: the WASM viewer proof in pinned Chrome (M7.4, R-024; blueprint 17.5).
 *
 * Serves viewer/web on 127.0.0.1, opens the page in headless Chrome
 * 149.0.7827.102, sets the file input to shards/web/deps.rl through
 * DOM.setFileInputFiles, and asserts:
 *   1. node and edge counts equal the manifest counts for deps.rl
 *   2. the DEFINED_IN seed query returns exactly one row with the expected path
 *   3. zero network requests after the file is set
 *   4. a rapid double click of Open yields exactly one open operation
 *   5. the page logs no error
 * Exit 0 with T024_PASS on success; exit 1 naming the failed check otherwise.
 */
import { createServer } from 'node:http';
import { readFile, writeFile } from 'node:fs/promises';
import { existsSync } from 'node:fs';
import { spawn } from 'node:child_process';
import path from 'node:path';
import url from 'node:url';
import CDP from 'chrome-remote-interface';

const here = path.dirname(url.fileURLToPath(import.meta.url));
const root = path.resolve(here, '..', '..');
const webDir = path.join(root, 'viewer', 'web');
const shardFile = path.join(root, 'shards', 'web', 'deps.rl');
const manifestPath = path.join(root, 'shards', 'generations', 'gen-76dfda3dbbe3-0adb2ca5', 'manifest.json');
const expectedJson = path.join(root, 'tests', 'golden', 'expected.json');
const CHROME = 'google-chrome';
const CDP_PORT = 9300 + Math.floor(Math.random() * 500);

const MIME = { '.html': 'text/html', '.js': 'text/javascript', '.wasm': 'application/wasm' };

function fail(check, detail) {
  console.error(`T024_FAIL ${check}: ${detail}`);
  process.exit(1);
}

const server = createServer(async (req, res) => {
  const rel = req.url === '/' ? 'index.html' : req.url.replace(/^\//, '');
  const file = path.join(webDir, rel);
  try {
    const body = await readFile(file);
    res.writeHead(200, { 'content-type': MIME[path.extname(file)] || 'application/octet-stream' });
    res.end(body);
  } catch {
    res.writeHead(404); res.end('not found');
  }
});
await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
const HTTP_PORT = server.address().port;

const chrome = spawn(CHROME, [
  '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
  `--remote-debugging-port=${CDP_PORT}`, '--user-data-dir=/tmp/t024-profile',
  'about:blank',
], { stdio: 'ignore' });
process.on('exit', () => { try { chrome.kill('SIGKILL'); } catch {} server.close(); });

let client;
for (let i = 0; i < 50; i++) {
  try {
    client = await CDP({ port: CDP_PORT });
    break;
  } catch {
    await new Promise((r) => setTimeout(r, 200));
  }
}
if (!client) fail('chrome_start', 'no CDP connection after 10s');

const { Page, Runtime, DOM, Network } = client;
await Promise.all([Page.enable(), Runtime.enable(), DOM.enable(), Network.enable()]);

// expectation data
const manifest = JSON.parse(await readFile(manifestPath, 'utf8'));
const expected = JSON.parse(await readFile(expectedJson, 'utf8'));
const wantNodes = manifest.shards['deps.rl'].nodes;
const wantEdges = manifest.shards['deps.rl'].edges;
const seedId = expected.seed_symbol_id;

let requestsAfterSet = 0;
let fileSet = false;
Network.requestWillBeSent(() => { if (fileSet) requestsAfterSet += 1; });

const consoleErrors = [];
Runtime.consoleAPICalled((event) => {
  if (event.type === 'error') consoleErrors.push(JSON.stringify(event.args));
});
Runtime.exceptionThrown((event) => {
  consoleErrors.push(event.exceptionDetails.text + ' ' +
    (event.exceptionDetails.exception?.description || ''));
});

await Page.navigate({ url: `http://127.0.0.1:${HTTP_PORT}/index.html` });
await new Promise((resolve) => {
  const timer = setTimeout(resolve, 10000);
  Page.loadEventFired(() => { clearTimeout(timer); resolve(); });
});

// wait for the module to signal readiness (Open enabled)
async function evaluate(expr) {
  const reply = await Runtime.evaluate({ expression: expr, returnByValue: true, awaitPromise: true });
  if (reply.exceptionDetails) {
    throw new Error(reply.exceptionDetails.text + ' ' +
      (reply.exceptionDetails.exception?.description || ''));
  }
  return reply.result.value;
}

for (let i = 0; i < 50; i++) {
  if (await evaluate('!document.getElementById("open").disabled')) break;
  await new Promise((r) => setTimeout(r, 200));
  if (i === 49) fail('page_ready', 'Open never became enabled');
}

// set the file input through the DevTools DOM domain
const doc = await DOM.getDocument();
const input = await DOM.querySelector({ nodeId: doc.root.nodeId, selector: '#file' });
await DOM.setFileInputFiles({ nodeId: input.nodeId, files: [shardFile] });
fileSet = true;

// click Open twice synchronously — the second click must be a no-op
await evaluate('document.getElementById("open").click(); document.getElementById("open").click(); true');

// wait for the result text
let resultText = '';
for (let i = 0; i < 100; i++) {
  resultText = await evaluate('document.getElementById("result").textContent');
  if (resultText.includes('sample')) break;
  await new Promise((r) => setTimeout(r, 200));
  if (i === 99) fail('open_result', 'the result area never filled');
}

const openCount = await evaluate('window.__openCount || 0');
if (openCount !== 1) fail('one_open', `expected exactly one open operation, saw ${openCount}`);

// counts query through the page's own open bundle
async function query(stmt) {
  const expr = `window.__relateDb.execute(${JSON.stringify(stmt)})`;
  const text = await evaluate(expr);
  return JSON.parse(text);
}

const nodesReply = await query('MATCH (n) RETURN count(n) AS c');
const gotNodes = nodesReply.rows?.[0]?.c ?? nodesReply[0]?.c;
const edgesReply = await query('MATCH ()-[r]->() RETURN count(r) AS c');
const gotEdges = edgesReply.rows?.[0]?.c ?? edgesReply[0]?.c;
if (gotNodes !== wantNodes) fail('node_count', `got ${gotNodes}, manifest wants ${wantNodes}`);
if (gotEdges !== wantEdges) fail('edge_count', `got ${gotEdges}, manifest wants ${wantEdges}`);

// seed query with paramsJson
const seedStmt = 'MATCH (s:Symbol {id: $sid})-[:DEFINED_IN]->(f:File) RETURN f.path AS path';
const seedReply = await evaluate(
  `window.__relateDb.execute(${JSON.stringify(seedStmt)}, ${JSON.stringify(JSON.stringify({ sid: seedId }))})`
);
const seedRows = JSON.parse(seedReply);
const seedRowsList = seedRows.rows ?? seedRows;
if (!Array.isArray(seedRowsList) || seedRowsList.length !== 1) {
  fail('seed_rows', `expected exactly one row, got ${JSON.stringify(seedRows).slice(0, 200)}`);
}
if (seedRowsList[0].path !== 'src/requests/help.py') {
  fail('seed_path', `got ${seedRowsList[0].path}`);
}

// the explorer rendered the same graph on canvas (M7.9 visual explorer)
const graphCounts = JSON.parse(await evaluate('JSON.stringify(window.__graphCounts || null)'));
if (!graphCounts) fail('graph_render', 'window.__graphCounts never set — explorer did not mount');
if (graphCounts.nodes !== wantNodes) fail('graph_nodes', `rendered ${graphCounts.nodes}, manifest wants ${wantNodes}`);
if (graphCounts.edges !== wantEdges) fail('graph_edges', `rendered ${graphCounts.edges}, manifest wants ${wantEdges}`);

// zero network requests after the file was set — settle briefly first
await new Promise((r) => setTimeout(r, 1000));
if (requestsAfterSet !== 0) fail('network', `${requestsAfterSet} requests after the file was set`);

const errorText = await evaluate('document.getElementById("error").textContent');
if (errorText.trim()) fail('page_error', errorText.slice(0, 300));
const realErrors = consoleErrors.filter((e) => !e.includes('deprecated'));
if (realErrors.length) fail('console_error', realErrors[0].slice(0, 300));

console.log(`T024_PASS nodes=${gotNodes} edges=${gotEdges} seed_rows=1 ` +
  `graph=${graphCounts.nodes}/${graphCounts.edges} requests_after_set=0 opens=${openCount}`);
chrome.kill('SIGKILL');
server.close();
process.exit(0);
